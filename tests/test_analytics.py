"""Tests for the analytics + CLI rendering/export layer.

These exercise :func:`lifescope.analytics.queries.build_report` against the
deterministic ``seeded_db`` corpus (see ``conftest.py``), the JSON/CSV
exporters, and every rich renderer entry point. Rendering is verified by writing
into a headless :class:`rich.console.Console` and asserting non-empty,
non-raising output — exact glyph layout is intentionally not pinned.
"""

from __future__ import annotations

import io
import json
from datetime import date
from typing import Any

import pytest
from conftest import SEED_EXPECTATIONS, SEED_RANGE_END, SEED_RANGE_START
from rich.console import Console

from lifescope.analytics.queries import build_captures, build_report, fmt_minutes
from lifescope.analytics.ranges import RangeSpec
from lifescope.analytics.report import (
    SECTIONS,
    export_csv,
    export_json,
    render_report,
    render_streaks,
)
from lifescope.storage import Database

# Top-level keys build_report must always emit (the report.py rendering contract).
_EXPECTED_REPORT_KEYS = {
    "meta",
    "overview",
    "time_breakdown",
    "dopamine",
    "daily_focus",
    "hourly_focus",
    "top_activities",
    "apps",
    "alerts",
    "health",
    "insights",
    "timeline",
    "dropped_frames",
    "discipline_score",
}

# Allowance for percentage rounding when summing per-row percentages.
_PCT_ROUNDING_TOLERANCE = 1.0


def _seed_spec() -> RangeSpec:
    """The inclusive [2026-06-10 .. 2026-06-12] span documented in conftest."""
    return RangeSpec(
        start=SEED_RANGE_START,
        end=SEED_RANGE_END,
        label="Seed range",
        kind="range",
    )


def _headless_console() -> tuple[Console, io.StringIO]:
    """A rich Console writing to a StringIO buffer (no TTY, no colour)."""
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=False, width=100)
    return console, buffer


def _assert_json_native(value: Any) -> None:
    """Recursively assert every leaf is a JSON-native type."""
    if isinstance(value, dict):
        for key, sub in value.items():
            assert isinstance(key, str), f"non-str dict key: {key!r}"
            _assert_json_native(sub)
    elif isinstance(value, list):
        for sub in value:
            _assert_json_native(sub)
    else:
        assert value is None or isinstance(
            value, (str, int, float, bool)
        ), f"non-JSON-native leaf: {value!r} ({type(value).__name__})"


# ── build_report ─────────────────────────────────────────────────────────────
def test_build_report_has_expected_top_level_keys(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    assert set(report.keys()) == _EXPECTED_REPORT_KEYS


def test_build_report_overview_matches_seed(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    ov = report["overview"]
    assert ov["total_minutes"] == SEED_EXPECTATIONS["total_minutes"]
    assert ov["screenshots"] == SEED_EXPECTATIONS["screenshots"]
    assert ov["monitors"] == SEED_EXPECTATIONS["monitors"]
    assert ov["sessions"] == SEED_EXPECTATIONS["sessions"]
    assert ov["avg_focus"] == round(SEED_EXPECTATIONS["avg_focus"])
    assert ov["hours_str"] == fmt_minutes(SEED_EXPECTATIONS["total_minutes"])


def test_time_breakdown_percentages_sum_to_100(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    rows = report["time_breakdown"]
    assert rows, "expected non-empty time breakdown for seeded data"
    total_pct = sum(r["pct"] for r in rows)
    assert abs(total_pct - 100.0) <= _PCT_ROUNDING_TOLERANCE


def test_time_breakdown_minutes_match_seed(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    by_cat = {r["category"]: r["minutes"] for r in report["time_breakdown"]}
    assert by_cat == SEED_EXPECTATIONS["category_minutes"]


def test_discipline_score_in_range(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    score = report["discipline_score"]
    assert isinstance(score, int)
    assert 0 <= score <= 100


def test_discipline_score_matches_seed(seeded_db: Database) -> None:
    # deep_work (20) + learning (10) = 30 of 80 minutes -> 37.5% -> 38.
    report = build_report(seeded_db, _seed_spec())
    expected = round((20 + 10) / SEED_EXPECTATIONS["total_minutes"] * 100)
    assert report["discipline_score"] == expected


def test_report_is_fully_json_native(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    _assert_json_native(report)


def test_timeline_is_chronological_audit_of_valid_snapshots(
    seeded_db: Database,
) -> None:
    report = build_report(seeded_db, _seed_spec())
    timeline = report["timeline"]
    # One entry per valid snapshot in range (parse_error excluded), newest first.
    assert len(timeline) == SEED_EXPECTATIONS["screenshots"]
    timestamps = [e["timestamp"] for e in timeline]
    assert timestamps == sorted(timestamps, reverse=True)
    # Each entry carries the human-facing fields the timeline card renders.
    first = timeline[0]
    for key in ("clock", "activity", "category", "app_name", "focus_score", "alert"):
        assert key in first
    assert isinstance(first["alert"], bool)


def test_dropped_frames_counts_parse_errors(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    # The single parse_error row in range is surfaced, not silently hidden.
    assert report["dropped_frames"] == 1


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (0, "0h 00m"),
        (45, "0h 45m"),
        (60, "1h 00m"),
        (130, "2h 10m"),
        (-5, "0h 00m"),  # negatives clamp to zero
    ],
)
def test_fmt_minutes_formatting(minutes: int, expected: str) -> None:
    assert fmt_minutes(minutes) == expected


# ── export_json ──────────────────────────────────────────────────────────────
def test_export_json_round_trips(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    payload = export_json(report)
    restored = json.loads(payload)  # raises if invalid JSON
    assert _EXPECTED_REPORT_KEYS.issubset(restored.keys())
    assert restored["overview"]["total_minutes"] == SEED_EXPECTATIONS["total_minutes"]


# ── export_csv ───────────────────────────────────────────────────────────────
def test_export_csv_header_plus_one_row_per_snapshot(seeded_db: Database) -> None:
    spec = _seed_spec()
    csv_text = export_csv(seeded_db, spec)
    assert csv_text, "expected non-empty CSV for seeded data"

    raw = seeded_db.raw_rows(*spec.as_params())
    assert raw, "raw_rows should return the in-range snapshots"

    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    # One header line + exactly one data row per raw snapshot row.
    assert len(lines) == len(raw) + 1
    header = lines[0].split(",")
    assert set(raw[0].keys()) == set(header)


def test_export_csv_empty_range_is_empty(tmp_db: Database) -> None:
    # A range with no snapshots yields empty CSV text (no header row).
    csv_text = export_csv(tmp_db, _seed_spec())
    assert csv_text == ""


# ── render_report ────────────────────────────────────────────────────────────
def test_render_full_report_runs(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    console, buffer = _headless_console()
    render_report(console, report, section=None)
    out = buffer.getvalue()
    assert out.strip(), "full report rendered no output"
    assert "OVERVIEW" in out


@pytest.mark.parametrize("section", SECTIONS)
def test_render_each_section_runs(seeded_db: Database, section: str) -> None:
    report = build_report(seeded_db, _seed_spec())
    console, buffer = _headless_console()
    render_report(console, report, section=section)
    assert buffer.getvalue().strip(), f"section {section!r} rendered no output"


def test_render_unknown_section_raises(seeded_db: Database) -> None:
    report = build_report(seeded_db, _seed_spec())
    console, _buffer = _headless_console()
    with pytest.raises(ValueError):
        render_report(console, report, section="not_a_section")


# ── render_streaks ───────────────────────────────────────────────────────────
def test_render_streaks_runs(seeded_db: Database) -> None:
    console, buffer = _headless_console()
    render_streaks(console, seeded_db)
    assert buffer.getvalue().strip(), "streaks rendered no output"


def test_render_streaks_empty_db_runs(tmp_db: Database) -> None:
    console, buffer = _headless_console()
    render_streaks(console, tmp_db)
    assert buffer.getvalue().strip(), "empty streaks rendered no output"


# ── build_captures (drill-down) ───────────────────────────────────────────────
def test_build_captures_for_activity_counts_and_total(seeded_db: Database) -> None:
    out = build_captures(seeded_db, _seed_spec(), activity="Scrolling feed")
    assert out["kind"] == "activity"
    assert out["label"] == "Scrolling feed"
    # 3 captures: 10 + 10 + 20 minutes = 40.
    assert out["count"] == 3
    assert out["total_minutes"] == SEED_EXPECTATIONS["top_activity_minutes"]
    assert out["hours_str"] == fmt_minutes(40)
    assert len(out["captures"]) == 3


def test_build_captures_estimation_mentions_total(seeded_db: Database) -> None:
    out = build_captures(seeded_db, _seed_spec(), activity="Writing Python")
    # Both "Writing Python" rows are 10-min captures → a precise fixed-cadence note.
    assert "10 min" in out["estimation"]
    assert out["hours_str"] in out["estimation"]


def test_build_captures_for_app(seeded_db: Database) -> None:
    out = build_captures(seeded_db, _seed_spec(), app_name="Twitter")
    assert out["kind"] == "app"
    assert out["count"] == 2
    assert all(c["app_name"] == "Twitter" for c in out["captures"])


def test_build_captures_is_json_native(seeded_db: Database) -> None:
    out = build_captures(seeded_db, _seed_spec(), activity="Scrolling feed")
    _assert_json_native(out)
    # Round-trips without a custom encoder.
    assert json.loads(json.dumps(out))["count"] == 3


def test_build_captures_empty_for_unknown_activity(seeded_db: Database) -> None:
    out = build_captures(seeded_db, _seed_spec(), activity="nonexistent activity")
    assert out["count"] == 0
    assert out["captures"] == []
    assert "No captures" in out["estimation"]


def test_build_captures_image_url_maps_screenshot_path(tmp_db: Database) -> None:
    from datetime import datetime

    from lifescope.models import Analysis, Category, Dopamine, Session, Snapshot

    tmp_db.start_session(Session(session_id="c1", started_at=datetime(2026, 6, 16, 8, 0)))
    snap = Snapshot(
        timestamp=datetime(2026, 6, 16, 9, 0),
        monitor_index=0,
        analysis=Analysis(
            activity="Coding", category=Category.DEEP_WORK, dopamine_level=Dopamine.LOW,
            focus_score=80, app_name="VSCode", details="d", discipline_alert=False, tags=[],
        ),
        session_id="c1",
        interval_minutes=5,
        screenshot_path="screenshots/2026/06/16/09-00-00_monitor0.jpg",
    )
    tmp_db.insert_snapshot(snap)
    spec = RangeSpec(start=date(2026, 6, 16), end=date(2026, 6, 16), label="d", kind="day")
    out = build_captures(tmp_db, spec, activity="Coding")
    assert out["captures"][0]["image_url"] == "/media/screenshots/2026/06/16/09-00-00_monitor0.jpg"
