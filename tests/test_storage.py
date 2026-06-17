"""Tests for the storage DAO read path against the documented seed corpus.

These rely on the ``seeded_db`` fixture and the ``SEED_*`` expectations declared
in conftest.py. Every assertion verifies that parse_error rows and out-of-range
rows are correctly excluded.
"""

from __future__ import annotations

from datetime import date, datetime

from conftest import SEED_EXPECTATIONS, SEED_RANGE_END, SEED_RANGE_START

from lifescope.models import Analysis, Category, Dopamine, Session, Snapshot
from lifescope.storage import Database

START = SEED_RANGE_START
END = SEED_RANGE_END


# ── overview_totals ───────────────────────────────────────────────────────────
class TestOverviewTotals:
    def test_totals(self, seeded_db: Database) -> None:
        totals = seeded_db.overview_totals(START, END)
        assert totals["screenshots"] == SEED_EXPECTATIONS["screenshots"]
        assert totals["total_minutes"] == SEED_EXPECTATIONS["total_minutes"]
        assert totals["monitors"] == SEED_EXPECTATIONS["monitors"]
        assert totals["sessions"] == SEED_EXPECTATIONS["sessions"]
        assert round(totals["avg_focus"], 4) == round(SEED_EXPECTATIONS["avg_focus"], 4)

    def test_out_of_range_row_excluded(self, seeded_db: Database) -> None:
        # The 2026-06-20 deep_work row (focus 99) is outside the window.
        totals = seeded_db.overview_totals(START, END)
        # If it leaked in, screenshots would be 8 and avg_focus would shift.
        assert totals["screenshots"] == 7

    def test_empty_range_returns_zeros(self, seeded_db: Database) -> None:
        totals = seeded_db.overview_totals(date(2020, 1, 1), date(2020, 1, 2))
        assert totals["screenshots"] == 0
        assert totals["total_minutes"] == 0
        assert totals["avg_focus"] == 0


# ── category_breakdown ────────────────────────────────────────────────────────
class TestCategoryBreakdown:
    def test_counts_and_minutes(self, seeded_db: Database) -> None:
        rows = seeded_db.category_breakdown(START, END)
        counts = {r["category"]: r["cnt"] for r in rows}
        minutes = {r["category"]: r["total_minutes"] for r in rows}
        assert counts == SEED_EXPECTATIONS["category_counts"]
        assert minutes == SEED_EXPECTATIONS["category_minutes"]

    def test_ordered_by_minutes_desc(self, seeded_db: Database) -> None:
        rows = seeded_db.category_breakdown(START, END)
        mins = [r["total_minutes"] for r in rows]
        assert mins == sorted(mins, reverse=True)
        # distraction has the most minutes (40)
        assert rows[0]["category"] == "distraction"

    def test_parse_error_break_row_excluded(self, seeded_db: Database) -> None:
        rows = seeded_db.category_breakdown(START, END)
        # The only BREAK row in range is the parse_error one -> no "break" entry.
        assert "break" not in {r["category"] for r in rows}


# ── dopamine_breakdown ────────────────────────────────────────────────────────
class TestDopamineBreakdown:
    def test_counts(self, seeded_db: Database) -> None:
        rows = seeded_db.dopamine_breakdown(START, END)
        counts = {r["dopamine_level"]: r["cnt"] for r in rows}
        # low: 2 deep_work; medium: learning + communication = 2; high: 3 distraction
        assert counts == {"low": 2, "medium": 2, "high": 3}


# ── daily_focus ───────────────────────────────────────────────────────────────
class TestDailyFocus:
    def test_per_day_focus_count_alerts(self, seeded_db: Database) -> None:
        rows = {r["date"]: r for r in seeded_db.daily_focus(START, END)}
        for day, expected in SEED_EXPECTATIONS["daily"].items():
            assert rows[day]["cnt"] == expected["cnt"]
            assert rows[day]["alerts"] == expected["alerts"]
            assert round(rows[day]["avg_focus"], 4) == round(expected["avg_focus"], 4)

    def test_ordered_by_date(self, seeded_db: Database) -> None:
        dates = [r["date"] for r in seeded_db.daily_focus(START, END)]
        assert dates == sorted(dates)
        assert dates == ["2026-06-10", "2026-06-11", "2026-06-12"]


# ── hourly_focus ──────────────────────────────────────────────────────────────
class TestHourlyFocus:
    def test_groups_by_hour(self, seeded_db: Database) -> None:
        rows = {r["hour"]: r for r in seeded_db.hourly_focus(START, END)}
        # hour 9 has: deep_work(90), learning(70), communication(50) -> avg 70
        assert round(rows[9]["avg_focus"], 4) == round((90 + 70 + 50) / 3, 4)
        # hour 22 only the 20-minute TikTok row
        assert rows[22]["total_minutes"] == 20


# ── top_activities ────────────────────────────────────────────────────────────
class TestTopActivities:
    def test_top_activity_by_minutes(self, seeded_db: Database) -> None:
        rows = seeded_db.top_activities(START, END)
        top = rows[0]
        assert top["activity"] == SEED_EXPECTATIONS["top_activity"]
        assert top["total_minutes"] == SEED_EXPECTATIONS["top_activity_minutes"]
        assert top["cnt"] == 3  # three "Scrolling feed" rows

    def test_limit_respected(self, seeded_db: Database) -> None:
        rows = seeded_db.top_activities(START, END, limit=2)
        assert len(rows) == 2


# ── app_usage ─────────────────────────────────────────────────────────────────
class TestAppUsage:
    def test_app_minutes(self, seeded_db: Database) -> None:
        rows = {r["app_name"]: r for r in seeded_db.app_usage(START, END)}
        assert rows["VSCode"]["total_minutes"] == 20  # two deep_work rows
        assert rows["Twitter"]["total_minutes"] == 20  # two distraction rows
        assert rows["TikTok"]["total_minutes"] == 20  # single 20-min row
        # parse_error "unknown" app row must be excluded
        assert "unknown" not in rows


# ── alert_offenders ───────────────────────────────────────────────────────────
class TestAlertOffenders:
    def test_offender_counts(self, seeded_db: Database) -> None:
        rows = seeded_db.alert_offenders(START, END)
        counts = {r["app_name"]: r["alert_count"] for r in rows}
        assert counts == SEED_EXPECTATIONS["alert_offenders"]

    def test_ordered_desc(self, seeded_db: Database) -> None:
        rows = seeded_db.alert_offenders(START, END)
        assert rows[0]["app_name"] == "Twitter"  # 2 alerts, the most
        assert [r["alert_count"] for r in rows] == sorted(
            [r["alert_count"] for r in rows], reverse=True
        )


# ── alert_hours ───────────────────────────────────────────────────────────────
class TestAlertHours:
    def test_alert_hours(self, seeded_db: Database) -> None:
        rows = {r["hour"]: r["alert_count"] for r in seeded_db.alert_hours(START, END)}
        # alerts at hour 11 (Twitter d1), 14 (Twitter d2), 22 (TikTok d2)
        assert rows == {11: 1, 14: 1, 22: 1}


# ── category_activities ───────────────────────────────────────────────────────
class TestCategoryActivities:
    def test_distraction_activities(self, seeded_db: Database) -> None:
        rows = seeded_db.category_activities("distraction", START, END)
        assert len(rows) == 1
        assert rows[0]["activity"] == "Scrolling feed"
        assert rows[0]["total_minutes"] == 40
        assert rows[0]["cnt"] == 3

    def test_unknown_category_returns_empty(self, seeded_db: Database) -> None:
        assert seeded_db.category_activities("nonexistent", START, END) == []


# ── sessions_in_range ─────────────────────────────────────────────────────────
class TestSessionsInRange:
    def test_in_range_sessions(self, seeded_db: Database) -> None:
        rows = seeded_db.sessions_in_range(START, END)
        ids = {r["session_id"] for r in rows}
        # s1 and s2 produced in-range snapshots; s3 is only on 2026-06-20.
        assert ids == {"s1", "s2"}


# ── raw_rows ──────────────────────────────────────────────────────────────────
class TestRawRows:
    def test_raw_rows_include_parse_error(self, seeded_db: Database) -> None:
        # raw_rows is for CSV export and does NOT filter parse_error.
        rows = seeded_db.raw_rows(START, END)
        # 7 valid + 1 parse_error within range = 8
        assert len(rows) == 8
        assert any(r["parse_error"] == 1 for r in rows)

    def test_raw_rows_ordered_by_timestamp(self, seeded_db: Database) -> None:
        rows = seeded_db.raw_rows(START, END)
        ts = [r["timestamp"] for r in rows]
        assert ts == sorted(ts)


# ── timeline_rows / parse_error_count ──────────────────────────────────────────
class TestTimeline:
    def test_timeline_excludes_parse_error_and_orders_newest_first(
        self, seeded_db: Database
    ) -> None:
        rows = seeded_db.timeline_rows(START, END)
        # 7 valid rows in range; the parse_error row is excluded.
        assert len(rows) == 7
        assert all("unparseable" not in (r["activity"] or "") for r in rows)
        ts = [r["timestamp"] for r in rows]
        assert ts == sorted(ts, reverse=True)  # newest first

    def test_timeline_respects_limit(self, seeded_db: Database) -> None:
        rows = seeded_db.timeline_rows(START, END, limit=3)
        assert len(rows) == 3
        # With newest-first ordering, the cap keeps the most recent captures.
        assert rows[0]["timestamp"] >= rows[-1]["timestamp"]

    def test_parse_error_count(self, seeded_db: Database) -> None:
        # Exactly one parse_error row falls in range (2026-06-11 12:00).
        assert seeded_db.parse_error_count(START, END) == 1


# ── all_daily_focus ───────────────────────────────────────────────────────────
class TestAllDailyFocus:
    def test_spans_entire_dataset(self, seeded_db: Database) -> None:
        rows = {r["date"]: r for r in seeded_db.all_daily_focus()}
        # Includes the out-of-range 2026-06-20 day (focus 99) but not parse_error.
        assert "2026-06-20" in rows
        assert round(rows["2026-06-20"]["avg_focus"], 4) == 99.0
        assert set(rows.keys()) == {
            "2026-06-10", "2026-06-11", "2026-06-12", "2026-06-20",
        }


class TestCapturesFor:
    def test_drill_into_activity_returns_each_capture(self, seeded_db: Database) -> None:
        # "Scrolling feed" was recorded 3× (Twitter×2 + TikTok×1) in range.
        rows = seeded_db.captures_for(START, END, activity="Scrolling feed")
        assert len(rows) == 3
        assert {r["app_name"] for r in rows} == {"Twitter", "TikTok"}
        # Newest first.
        timestamps = [r["timestamp"] for r in rows]
        assert timestamps == sorted(timestamps, reverse=True)
        # Carries the columns the drill-down needs (incl. screenshot_path, tags).
        assert "screenshot_path" in rows[0]
        assert "tags" in rows[0]

    def test_drill_into_app_returns_only_that_app(self, seeded_db: Database) -> None:
        rows = seeded_db.captures_for(START, END, app_name="Twitter")
        assert len(rows) == 2
        assert all(r["app_name"] == "Twitter" for r in rows)

    def test_excludes_parse_error_rows(self, seeded_db: Database) -> None:
        # The "unparseable response" activity is a parse_error row → never returned.
        rows = seeded_db.captures_for(START, END, activity="unparseable response")
        assert rows == []

    def test_respects_range(self, seeded_db: Database) -> None:
        # "Writing Python" exists in range (2×) and out of range (2026-06-20).
        in_range = seeded_db.captures_for(START, END, activity="Writing Python")
        assert len(in_range) == 2
        out = seeded_db.captures_for(
            date(2026, 6, 20), date(2026, 6, 20), activity="Writing Python"
        )
        assert len(out) == 1

    def test_limit_caps_results(self, seeded_db: Database) -> None:
        rows = seeded_db.captures_for(START, END, activity="Scrolling feed", limit=1)
        assert len(rows) == 1


# ── write path round-trip ─────────────────────────────────────────────────────
class TestWritePath:
    def test_insert_returns_rowid_and_end_session_counts(self, tmp_db: Database) -> None:
        tmp_db.start_session(Session(session_id="w1", started_at=datetime(2026, 6, 14, 8, 0)))
        snap = Snapshot(
            timestamp=datetime(2026, 6, 14, 9, 0),
            monitor_index=0,
            analysis=Analysis(
                activity="Coding", category=Category.DEEP_WORK,
                dopamine_level=Dopamine.LOW, focus_score=80, app_name="VSCode",
                details="", discipline_alert=False, tags=[],
            ),
            session_id="w1",
            interval_minutes=10,
        )
        rowid = tmp_db.insert_snapshot(snap)
        assert rowid >= 1

        tmp_db.end_session("w1", datetime(2026, 6, 14, 10, 0))
        sessions = tmp_db.sessions_in_range(date(2026, 6, 14), date(2026, 6, 14))
        assert sessions[0]["total_snaps"] == 1
        assert sessions[0]["ended_at"] is not None

    def test_context_manager_closes(self, tmp_path) -> None:
        with Database(tmp_path / "ctx.db").init_schema() as db:
            assert db.overview_totals(date(2026, 1, 1), date(2026, 1, 1))["screenshots"] == 0


# ── idle-gate rows: excluded from analytics, counted separately ─────────────────
class TestIdleRows:
    def _idle_snap(self, ts: datetime, session_id: str) -> Snapshot:
        return Snapshot(
            timestamp=ts,
            monitor_index=0,
            analysis=Analysis.idle(),
            session_id=session_id,
            interval_minutes=10,
            is_idle=True,
        )

    def test_idle_rows_excluded_from_aggregates_but_counted(self, seeded_db: Database) -> None:
        before = seeded_db.overview_totals(START, END)["screenshots"]
        seeded_db.start_session(Session(session_id="idle-s", started_at=datetime(2026, 6, 11, 7, 0)))
        seeded_db.insert_snapshot(self._idle_snap(datetime(2026, 6, 11, 7, 30), "idle-s"))
        seeded_db.insert_snapshot(self._idle_snap(datetime(2026, 6, 11, 7, 40), "idle-s"))

        # Activity roll-ups are unchanged — idle rows do not skew focus/category.
        assert seeded_db.overview_totals(START, END)["screenshots"] == before
        assert "break" not in {r["category"] for r in seeded_db.category_breakdown(START, END)}
        assert all(
            "idle" not in (r["activity"] or "") for r in seeded_db.timeline_rows(START, END)
        )
        # ...but the idle gate's savings are observable, and raw export keeps them.
        assert seeded_db.idle_count(START, END) == 2
        raw = seeded_db.raw_rows(START, END)
        assert sum(int(r["is_idle"]) for r in raw) == 2
