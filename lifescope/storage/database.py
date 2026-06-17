"""SQLite data-access layer.

A thin, explicit DAO over the stdlib ``sqlite3`` module — no ORM. Two groups of
methods:

* **Write path** used by the tracker daemon: :meth:`start_session`,
  :meth:`end_session`, :meth:`insert_snapshot`.
* **Read path** used by the analytics layer: aggregate queries scoped to an
  inclusive ``[start, end]`` date range, each returning plain dict rows.

All queries are parameterised. Dates are passed as ``YYYY-MM-DD`` strings (or
``datetime.date``) and compared against the indexed ``date`` column.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from types import TracebackType
from typing import Any

from lifescope.models import Session, Snapshot

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# Rows excluded from the activity analytics: ones the model could not parse, and
# idle rows the screen-diff gate stored without a vision call (a static screen
# carries no model-inferred activity, so counting it as a focus=0 break would skew
# focus/category aggregates). Idle rows are still kept in the table — they feed the
# HMI recovery/away signals and appear in raw exports — just not the v1 roll-ups.
# IFNULL guards databases migrated from v1 where the column may read NULL.
_VALID = "parse_error = 0 AND IFNULL(is_idle, 0) = 0"


def _d(value: str | date) -> str:
    return value.isoformat() if isinstance(value, date) else str(value)


class Database:
    """Connection-owning DAO. Use as a context manager or call :meth:`close`."""

    def __init__(self, path: str | Path, *, check_same_thread: bool = True) -> None:
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=check_same_thread)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    def init_schema(self) -> Database:
        """Create tables and indexes if they do not exist (idempotent).

        ``CREATE TABLE IF NOT EXISTS`` creates the new v2 tables but cannot add a
        column to a ``snapshots`` table that already exists from a v1 install, so
        :meth:`_migrate_columns` performs the additive column back-fill afterwards.
        Both steps are safe to run on every startup.
        """
        self._conn.executescript(_SCHEMA_PATH.read_text(encoding="utf-8"))
        self._migrate_columns()
        self._conn.commit()
        return self

    # New nullable/defaulted columns added to existing tables, keyed by table.
    # Each is applied with ``ALTER TABLE ... ADD COLUMN`` only when absent, so an
    # upgrade from a v1 database gains them without data loss and a fresh database
    # (already carrying them from schema.sql) is left untouched.
    _COLUMN_MIGRATIONS: dict[str, dict[str, str]] = {
        "snapshots": {"is_idle": "INTEGER DEFAULT 0"},
    }

    def _migrate_columns(self) -> None:
        """Add any missing additive columns to pre-existing tables (idempotent)."""
        for table, columns in self._COLUMN_MIGRATIONS.items():
            existing = {
                str(row["name"])
                for row in self.query(f"PRAGMA table_info({table})")
            }
            for name, decl in columns.items():
                if name not in existing:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # ── Low-level helpers ─────────────────────────────────────────────────────
    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        cur = self._conn.execute(sql, tuple(params))
        return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        cur = self._conn.execute(sql, tuple(params))
        row = cur.fetchone()
        return dict(row) if row else None

    # ── Write path (tracker) ──────────────────────────────────────────────────
    def start_session(self, session: Session) -> None:
        self._conn.execute(
            "INSERT OR IGNORE INTO sessions (session_id, started_at, total_snaps) "
            "VALUES (?, ?, 0)",
            (session.session_id, session.started_at.isoformat(sep=" ", timespec="seconds")),
        )
        self._conn.commit()

    def end_session(self, session_id: str, ended_at: datetime) -> None:
        self._conn.execute(
            "UPDATE sessions SET ended_at = ?, "
            "total_snaps = (SELECT COUNT(*) FROM snapshots WHERE session_id = ?) "
            "WHERE session_id = ?",
            (ended_at.isoformat(sep=" ", timespec="seconds"), session_id, session_id),
        )
        self._conn.commit()

    def insert_snapshot(self, snapshot: Snapshot) -> int:
        row = snapshot.to_row()
        cols = ", ".join(row.keys())
        placeholders = ", ".join(["?"] * len(row))
        cur = self._conn.execute(
            f"INSERT INTO snapshots ({cols}) VALUES ({placeholders})",
            tuple(row.values()),
        )
        self._conn.commit()
        return int(cur.lastrowid or 0)

    # ── Read path (analytics) ─────────────────────────────────────────────────
    def overview_totals(self, start: str | date, end: str | date) -> dict[str, Any]:
        row = self.query_one(
            f"""
            SELECT COUNT(*)                         AS screenshots,
                   COALESCE(SUM(interval_minutes),0) AS total_minutes,
                   COUNT(DISTINCT monitor_index)     AS monitors,
                   COALESCE(AVG(focus_score),0)      AS avg_focus,
                   COUNT(DISTINCT session_id)        AS sessions
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID}
            """,
            (_d(start), _d(end)),
        )
        return row or {
            "screenshots": 0,
            "total_minutes": 0,
            "monitors": 0,
            "avg_focus": 0,
            "sessions": 0,
        }

    def category_breakdown(self, start: str | date, end: str | date) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT category,
                   COUNT(*)                          AS cnt,
                   COALESCE(SUM(interval_minutes),0) AS total_minutes
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID}
            GROUP BY category
            ORDER BY total_minutes DESC
            """,
            (_d(start), _d(end)),
        )

    def dopamine_breakdown(self, start: str | date, end: str | date) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT dopamine_level,
                   COUNT(*)                          AS cnt,
                   COALESCE(SUM(interval_minutes),0) AS total_minutes
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID}
            GROUP BY dopamine_level
            """,
            (_d(start), _d(end)),
        )

    def daily_focus(self, start: str | date, end: str | date) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT date,
                   AVG(focus_score)                              AS avg_focus,
                   COUNT(*)                                      AS cnt,
                   SUM(CASE WHEN discipline_alert=1 THEN 1 ELSE 0 END) AS alerts
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID}
            GROUP BY date
            ORDER BY date
            """,
            (_d(start), _d(end)),
        )

    def hourly_focus(self, start: str | date, end: str | date) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT hour,
                   AVG(focus_score)                  AS avg_focus,
                   COALESCE(SUM(interval_minutes),0) AS total_minutes
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID}
            GROUP BY hour
            ORDER BY hour
            """,
            (_d(start), _d(end)),
        )

    def top_activities(
        self, start: str | date, end: str | date, limit: int = 10
    ) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT activity,
                   COALESCE(SUM(interval_minutes),0) AS total_minutes,
                   COUNT(*)                          AS cnt,
                   AVG(focus_score)                  AS avg_focus
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID}
            GROUP BY activity
            ORDER BY total_minutes DESC
            LIMIT ?
            """,
            (_d(start), _d(end), limit),
        )

    def app_usage(
        self, start: str | date, end: str | date, limit: int = 15
    ) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT app_name,
                   COALESCE(SUM(interval_minutes),0) AS total_minutes,
                   COUNT(*)                          AS cnt,
                   AVG(focus_score)                  AS avg_focus
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID} AND app_name IS NOT NULL
            GROUP BY app_name
            ORDER BY total_minutes DESC
            LIMIT ?
            """,
            (_d(start), _d(end), limit),
        )

    def alert_offenders(
        self, start: str | date, end: str | date, limit: int = 10
    ) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT app_name,
                   COUNT(*) AS alert_count
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID} AND discipline_alert = 1
            GROUP BY app_name
            ORDER BY alert_count DESC
            LIMIT ?
            """,
            (_d(start), _d(end), limit),
        )

    def alert_hours(self, start: str | date, end: str | date) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT hour, COUNT(*) AS alert_count
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID} AND discipline_alert = 1
            GROUP BY hour
            ORDER BY alert_count DESC
            """,
            (_d(start), _d(end)),
        )

    def category_activities(
        self, category: str, start: str | date, end: str | date, limit: int = 10
    ) -> list[dict[str, Any]]:
        return self.query(
            f"""
            SELECT activity,
                   COALESCE(SUM(interval_minutes),0) AS total_minutes,
                   COUNT(*)                          AS cnt
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID} AND category = ?
            GROUP BY activity
            ORDER BY total_minutes DESC
            LIMIT ?
            """,
            (_d(start), _d(end), category, limit),
        )

    def sessions_in_range(self, start: str | date, end: str | date) -> list[dict[str, Any]]:
        """Sessions that produced any snapshot within the date range."""
        return self.query(
            """
            SELECT s.session_id, s.started_at, s.ended_at, s.total_snaps
            FROM sessions s
            WHERE s.session_id IN (
                SELECT DISTINCT session_id FROM snapshots WHERE date BETWEEN ? AND ?
            )
            ORDER BY s.started_at
            """,
            (_d(start), _d(end)),
        )

    def raw_rows(self, start: str | date, end: str | date) -> list[dict[str, Any]]:
        """All snapshot rows in range (used by CSV export)."""
        return self.query(
            "SELECT * FROM snapshots WHERE date BETWEEN ? AND ? ORDER BY timestamp",
            (_d(start), _d(end)),
        )

    def timeline_rows(
        self, start: str | date, end: str | date, limit: int = 200
    ) -> list[dict[str, Any]]:
        """Per-snapshot chronological rows for the dashboard timeline.

        Unlike the aggregate queries this returns *individual* captures — the
        raw record of what was on screen at each tick — so the UI can show an
        auditable, scrollable history rather than only roll-ups. Newest first,
        capped at ``limit``. ``parse_error`` rows are excluded (a frame the model
        could not read is not a real activity); their count is surfaced
        separately by the analytics layer so dropped frames stay visible.
        """
        return self.query(
            f"""
            SELECT timestamp, hour, activity, category, dopamine_level,
                   focus_score, app_name, details, discipline_alert,
                   interval_minutes, monitor_index
            FROM snapshots
            WHERE date BETWEEN ? AND ? AND {_VALID}
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (_d(start), _d(end), limit),
        )

    def parse_error_count(self, start: str | date, end: str | date) -> int:
        """How many captures in range the model could not read (dropped frames)."""
        row = self.query_one(
            "SELECT COUNT(*) AS n FROM snapshots "
            "WHERE date BETWEEN ? AND ? AND parse_error = 1",
            (_d(start), _d(end)),
        )
        return int(row["n"]) if row else 0

    def idle_count(self, start: str | date, end: str | date) -> int:
        """How many captures in range the idle gate skipped (no vision call).

        A direct measure of the token saving: each idle row is one vision call
        that did not happen because the screen was static.
        """
        row = self.query_one(
            "SELECT COUNT(*) AS n FROM snapshots "
            "WHERE date BETWEEN ? AND ? AND IFNULL(is_idle, 0) = 1",
            (_d(start), _d(end)),
        )
        return int(row["n"]) if row else 0

    def captures_for(
        self,
        start: str | date,
        end: str | date,
        *,
        activity: str | None = None,
        app_name: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Individual captures behind one aggregated activity or app row.

        This is the drill-down the dashboard uses when a "Top activity" / "App"
        row is clicked: it returns the *actual* snapshots that were grouped into
        that row — full (untruncated) activity/details text plus the saved
        ``screenshot_path`` — so the user can see the real evidence behind a
        summary line like ``"idle or screen…"`` instead of a clipped label.

        Exactly one of ``activity`` / ``app_name`` selects what to drill into.
        Newest first, capped at ``limit``. ``parse_error`` rows are excluded.
        """
        clauses = [f"date BETWEEN ? AND ? AND {_VALID}"]
        params: list[Any] = [_d(start), _d(end)]
        # NULL/empty activity (or app) is grouped under a sentinel by the
        # aggregate query; match those rows with IS NULL OR = '' so the
        # drill-down for an "unknown" bucket still resolves.
        if activity is not None:
            if activity:
                clauses.append("activity = ?")
                params.append(activity)
            else:
                clauses.append("(activity IS NULL OR activity = '')")
        if app_name is not None:
            if app_name:
                clauses.append("app_name = ?")
                params.append(app_name)
            else:
                clauses.append("(app_name IS NULL OR app_name = '')")
        params.append(limit)
        return self.query(
            f"""
            SELECT timestamp, hour, activity, category, dopamine_level,
                   focus_score, app_name, details, discipline_alert,
                   interval_minutes, monitor_index, screenshot_path, tags
            FROM snapshots
            WHERE {" AND ".join(clauses)}
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            params,
        )

    def all_daily_focus(self) -> list[dict[str, Any]]:
        """Per-day average focus across the entire dataset (used by --streaks)."""
        return self.query(
            f"""
            SELECT date,
                   AVG(focus_score) AS avg_focus,
                   SUM(CASE WHEN discipline_alert=1 THEN 1 ELSE 0 END) AS alerts
            FROM snapshots
            WHERE {_VALID}
            GROUP BY date
            ORDER BY date
            """
        )
