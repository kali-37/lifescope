"""Tests for the v2 schema additions and the additive column migration.

The migration must turn a *pre-existing v1* database (a ``snapshots`` table with
no ``is_idle`` column) into a v2 one without data loss, and must be safe to run on
every startup (idempotent). Fresh databases already carry the v2 shape from
``schema.sql`` and must be left untouched.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from lifescope.models import Analysis, Category, Dopamine, Session, Snapshot
from lifescope.storage import Database

# The exact v1 ``snapshots`` DDL (pre-is_idle), used to fabricate a legacy DB.
_V1_SNAPSHOTS_DDL = """
CREATE TABLE snapshots (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp        DATETIME  NOT NULL,
    date             DATE      NOT NULL,
    hour             INTEGER   NOT NULL,
    monitor_index    INTEGER   NOT NULL,
    screenshot_path  TEXT,
    activity         TEXT,
    category         TEXT      NOT NULL,
    dopamine_level   TEXT      NOT NULL,
    focus_score      INTEGER   NOT NULL,
    app_name         TEXT,
    details          TEXT,
    discipline_alert INTEGER   DEFAULT 0,
    tags             TEXT,
    interval_minutes INTEGER,
    parse_error      INTEGER   DEFAULT 0,
    raw_response     TEXT,
    session_id       TEXT      NOT NULL
);
"""


def _columns(db: Database, table: str) -> set[str]:
    return {str(r["name"]) for r in db.query(f"PRAGMA table_info({table})")}


def _table_names(db: Database) -> set[str]:
    return {
        str(r["name"])
        for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")
    }


# ── Fresh database ─────────────────────────────────────────────────────────────
class TestFreshSchema:
    def test_v2_tables_present(self, tmp_db: Database) -> None:
        tables = _table_names(tmp_db)
        assert {"snapshots", "sessions", "nudges", "presence", "daily_metrics"} <= tables

    def test_snapshots_has_is_idle(self, tmp_db: Database) -> None:
        assert "is_idle" in _columns(tmp_db, "snapshots")

    def test_nudges_columns(self, tmp_db: Database) -> None:
        assert {
            "id", "fired_at", "type", "trigger_signal",
            "outcome", "snooze_until", "session_id",
        } <= _columns(tmp_db, "nudges")

    def test_presence_columns(self, tmp_db: Database) -> None:
        assert {
            "id", "timestamp", "date", "hour", "session_id",
            "monitor_index", "present", "faces", "sitting_seconds", "source",
        } <= _columns(tmp_db, "presence")

    def test_daily_metrics_columns(self, tmp_db: Database) -> None:
        assert {
            "date", "hmi", "coverage", "sub_scores", "state", "computed_at",
        } <= _columns(tmp_db, "daily_metrics")


# ── Idempotency ─────────────────────────────────────────────────────────────────
class TestIdempotency:
    def test_init_schema_twice_is_safe(self, tmp_path: Path) -> None:
        db = Database(tmp_path / "ls.db").init_schema().init_schema()
        # Re-running must not duplicate or error; is_idle still present exactly once.
        cols = [r["name"] for r in db.query("PRAGMA table_info(snapshots)")]
        assert cols.count("is_idle") == 1
        db.close()


# ── Legacy v1 → v2 migration ────────────────────────────────────────────────────
class TestLegacyMigration:
    def _make_v1_db(self, path: Path) -> None:
        """Fabricate a v1 database file with one snapshot row and no is_idle."""
        conn = sqlite3.connect(path)
        conn.executescript(_V1_SNAPSHOTS_DDL)
        conn.execute(
            "INSERT INTO snapshots "
            "(timestamp, date, hour, monitor_index, category, dopamine_level, "
            " focus_score, parse_error, session_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2026-06-01 09:00:00", "2026-06-01", 9, 0, "deep_work", "low", 80, 0, "legacy"),
        )
        conn.commit()
        conn.close()

    def test_migration_adds_is_idle_and_preserves_rows(self, tmp_path: Path) -> None:
        path = tmp_path / "legacy.db"
        self._make_v1_db(path)

        db = Database(path).init_schema()
        # Column added...
        assert "is_idle" in _columns(db, "snapshots")
        # ...new tables created...
        assert {"nudges", "presence", "daily_metrics"} <= _table_names(db)
        # ...and the pre-existing row survived, defaulting is_idle to 0.
        rows = db.query("SELECT * FROM snapshots WHERE session_id = 'legacy'")
        assert len(rows) == 1
        assert rows[0]["is_idle"] == 0
        assert rows[0]["focus_score"] == 80
        db.close()

    def test_migration_is_idempotent_on_legacy_db(self, tmp_path: Path) -> None:
        path = tmp_path / "legacy.db"
        self._make_v1_db(path)
        # Two passes over the upgraded DB must not raise or re-add the column.
        db = Database(path).init_schema()
        db.init_schema()
        cols = [r["name"] for r in db.query("PRAGMA table_info(snapshots)")]
        assert cols.count("is_idle") == 1
        db.close()


# ── Idle snapshot round-trip ─────────────────────────────────────────────────────
class TestIdleSnapshotRoundTrip:
    def test_insert_idle_snapshot_persists_flag(self, tmp_db: Database) -> None:
        tmp_db.start_session(Session(session_id="s1", started_at=datetime(2026, 6, 14, 8, 0)))
        snap = Snapshot(
            timestamp=datetime(2026, 6, 14, 9, 0),
            monitor_index=0,
            analysis=Analysis(
                activity="idle", category=Category.BREAK, dopamine_level=Dopamine.LOW,
                focus_score=0, app_name="", details="", discipline_alert=False, tags=[],
            ),
            session_id="s1",
            interval_minutes=5,
            is_idle=True,
        )
        rowid = tmp_db.insert_snapshot(snap)
        assert rowid >= 1
        row = tmp_db.query_one("SELECT is_idle FROM snapshots WHERE id = ?", (rowid,))
        assert row is not None
        assert row["is_idle"] == 1

    def test_normal_snapshot_defaults_is_idle_zero(self, tmp_db: Database) -> None:
        tmp_db.start_session(Session(session_id="s2", started_at=datetime(2026, 6, 14, 8, 0)))
        snap = Snapshot(
            timestamp=datetime(2026, 6, 14, 9, 5),
            monitor_index=0,
            analysis=Analysis(
                activity="Coding", category=Category.DEEP_WORK, dopamine_level=Dopamine.LOW,
                focus_score=85, app_name="VSCode", details="", discipline_alert=False, tags=[],
            ),
            session_id="s2",
            interval_minutes=5,
        )
        rowid = tmp_db.insert_snapshot(snap)
        row = tmp_db.query_one("SELECT is_idle FROM snapshots WHERE id = ?", (rowid,))
        assert row is not None
        assert row["is_idle"] == 0
