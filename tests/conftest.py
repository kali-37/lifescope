"""Shared pytest fixtures for the LifeScope test suite.

Two reusable fixtures are exposed:

* ``tmp_db``     — a fresh, migrated :class:`Database` in a per-test ``tmp_path``.
* ``seeded_db``  — that same database pre-populated with a deterministic set of
  :class:`Snapshot` rows. The expected aggregates are documented in
  ``SEED_EXPECTATIONS`` below so analytics tests can assert against known numbers
  without re-deriving them.

All times are timezone-naive local datetimes, matching how the production
capture path stores them.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from lifescope.models import Analysis, Category, Dopamine, Snapshot
from lifescope.storage import Database

# ── Seed data design ─────────────────────────────────────────────────────────
# A small, hand-verifiable corpus spanning three days, one extra day used to
# prove that range filters exclude out-of-range rows, plus a parse_error row
# that MUST be ignored by every analytics query (the DAO filters `parse_error=0`).
#
# Layout (all interval_minutes = 10 unless noted; monitor_index = 0 unless noted):
#
#   2026-06-10 (in-range "day 1"), session "s1":
#     09:00  deep_work   focus=90  low     app="VSCode"   alert=0   activity="Writing Python"
#     10:00  deep_work   focus=80  low     app="VSCode"   alert=0   activity="Writing Python"  monitor_index=1
#     11:00  distraction focus=20  high    app="Twitter"  alert=1   activity="Scrolling feed"
#
#   2026-06-11 (in-range "day 2"), session "s2":
#     09:00  learning    focus=70  medium  app="YouTube"  alert=0   activity="Watching course"
#     14:00  distraction focus=10  high    app="Twitter"  alert=1   activity="Scrolling feed"
#     22:00  distraction focus=30  high    app="TikTok"   alert=1   activity="Scrolling feed"  interval=20
#
#   2026-06-12 (in-range "day 3"), session "s2":
#     09:00  communication focus=50 medium app="Slack"   alert=0   activity="Replying messages"
#
#   2026-06-20 (OUT OF RANGE), session "s3":
#     09:00  deep_work   focus=99  low     app="VSCode"   alert=0   activity="Writing Python"
#
#   2026-06-11 (in-range but parse_error=1 -> excluded everywhere), session "s2":
#     12:00  break       focus=0   medium  app="unknown"  alert=0   activity="unparseable response"
#
# The analytics RANGE used by SEED_EXPECTATIONS is the inclusive span
# [2026-06-10 .. 2026-06-12]. The 2026-06-20 row and the parse_error row are
# both outside this window / excluded, so they never contribute.
#
# Within [2026-06-10 .. 2026-06-12] there are 7 valid snapshots.

SEED_RANGE_START = date(2026, 6, 10)
SEED_RANGE_END = date(2026, 6, 12)

# Expected aggregates over [2026-06-10 .. 2026-06-12], parse_error rows excluded.
SEED_EXPECTATIONS = {
    # overview_totals
    "screenshots": 7,
    # interval minutes: 6 rows * 10 + one 20-min row = 80
    "total_minutes": 80,
    # monitor indices seen: 0 and 1 -> 2 distinct
    "monitors": 2,
    # distinct sessions in range: s1, s2 -> 2
    "sessions": 2,
    # avg focus over the 7 valid rows:
    # (90 + 80 + 20 + 70 + 10 + 30 + 50) / 7 = 350 / 7 = 50.0
    "avg_focus": 50.0,
    # category_breakdown counts
    "category_counts": {
        "deep_work": 2,
        "distraction": 3,
        "learning": 1,
        "communication": 1,
    },
    "category_minutes": {
        "deep_work": 20,
        "distraction": 40,  # 10 + 10 + 20
        "learning": 10,
        "communication": 10,
    },
    # daily_focus per date: (avg_focus, count, alerts)
    "daily": {
        "2026-06-10": {"avg_focus": (90 + 80 + 20) / 3, "cnt": 3, "alerts": 1},
        "2026-06-11": {"avg_focus": (70 + 10 + 30) / 3, "cnt": 3, "alerts": 2},
        "2026-06-12": {"avg_focus": 50.0, "cnt": 1, "alerts": 0},
    },
    # top_activities: "Scrolling feed" is the biggest by minutes (10+10+20=40)
    "top_activity": "Scrolling feed",
    "top_activity_minutes": 40,
    # alert_offenders: Twitter has 2 alerts, TikTok 1
    "alert_offenders": {"Twitter": 2, "TikTok": 1},
}


def _analysis(
    *,
    activity: str,
    category: Category,
    dopamine: Dopamine,
    focus: int,
    app: str,
    alert: bool,
    parse_error: bool = False,
) -> Analysis:
    """Construct an Analysis directly (bypassing the model parse path)."""
    return Analysis(
        activity=activity,
        category=category,
        dopamine_level=dopamine,
        focus_score=focus,
        app_name=app,
        details=f"{activity} in {app}",
        discipline_alert=alert,
        tags=[category.value],
        parse_error=parse_error,
    )


def _snap(
    *,
    ts: datetime,
    session_id: str,
    analysis: Analysis,
    monitor_index: int = 0,
    interval_minutes: int = 10,
) -> Snapshot:
    return Snapshot(
        timestamp=ts,
        monitor_index=monitor_index,
        analysis=analysis,
        session_id=session_id,
        interval_minutes=interval_minutes,
        screenshot_path=None,
    )


def _seed_rows() -> list[Snapshot]:
    """The deterministic snapshot corpus documented above."""
    C, D = Category, Dopamine
    return [
        # 2026-06-10, session s1
        _snap(
            ts=datetime(2026, 6, 10, 9, 0),
            session_id="s1",
            analysis=_analysis(
                activity="Writing Python", category=C.DEEP_WORK, dopamine=D.LOW,
                focus=90, app="VSCode", alert=False,
            ),
        ),
        _snap(
            ts=datetime(2026, 6, 10, 10, 0),
            session_id="s1",
            monitor_index=1,
            analysis=_analysis(
                activity="Writing Python", category=C.DEEP_WORK, dopamine=D.LOW,
                focus=80, app="VSCode", alert=False,
            ),
        ),
        _snap(
            ts=datetime(2026, 6, 10, 11, 0),
            session_id="s1",
            analysis=_analysis(
                activity="Scrolling feed", category=C.DISTRACTION, dopamine=D.HIGH,
                focus=20, app="Twitter", alert=True,
            ),
        ),
        # 2026-06-11, session s2
        _snap(
            ts=datetime(2026, 6, 11, 9, 0),
            session_id="s2",
            analysis=_analysis(
                activity="Watching course", category=C.LEARNING, dopamine=D.MEDIUM,
                focus=70, app="YouTube", alert=False,
            ),
        ),
        _snap(
            ts=datetime(2026, 6, 11, 14, 0),
            session_id="s2",
            analysis=_analysis(
                activity="Scrolling feed", category=C.DISTRACTION, dopamine=D.HIGH,
                focus=10, app="Twitter", alert=True,
            ),
        ),
        _snap(
            ts=datetime(2026, 6, 11, 22, 0),
            session_id="s2",
            interval_minutes=20,
            analysis=_analysis(
                activity="Scrolling feed", category=C.DISTRACTION, dopamine=D.HIGH,
                focus=30, app="TikTok", alert=True,
            ),
        ),
        # parse_error row on 2026-06-11 — must be excluded everywhere
        _snap(
            ts=datetime(2026, 6, 11, 12, 0),
            session_id="s2",
            analysis=_analysis(
                activity="unparseable response", category=C.BREAK, dopamine=D.MEDIUM,
                focus=0, app="unknown", alert=False, parse_error=True,
            ),
        ),
        # 2026-06-12, session s2
        _snap(
            ts=datetime(2026, 6, 12, 9, 0),
            session_id="s2",
            analysis=_analysis(
                activity="Replying messages", category=C.COMMUNICATION, dopamine=D.MEDIUM,
                focus=50, app="Slack", alert=False,
            ),
        ),
        # 2026-06-20 — OUT OF RANGE, session s3
        _snap(
            ts=datetime(2026, 6, 20, 9, 0),
            session_id="s3",
            analysis=_analysis(
                activity="Writing Python", category=C.DEEP_WORK, dopamine=D.LOW,
                focus=99, app="VSCode", alert=False,
            ),
        ),
    ]


@pytest.fixture()
def tmp_db(tmp_path: Path) -> Database:
    """A fresh migrated Database living in the test's tmp_path."""
    db = Database(tmp_path / "lifescope.db").init_schema()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def seeded_db(tmp_db: Database) -> Database:
    """``tmp_db`` pre-populated with the documented seed corpus.

    Sessions are registered so :meth:`Database.sessions_in_range` resolves them,
    then every snapshot is inserted.
    """
    from lifescope.models import Session

    for sid, started in (
        ("s1", datetime(2026, 6, 10, 8, 55)),
        ("s2", datetime(2026, 6, 11, 8, 55)),
        ("s3", datetime(2026, 6, 20, 8, 55)),
    ):
        tmp_db.start_session(Session(session_id=sid, started_at=started))

    for snap in _seed_rows():
        tmp_db.insert_snapshot(snap)
    return tmp_db
