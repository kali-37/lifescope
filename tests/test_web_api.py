"""Tests for the dashboard JSON API layer (no sockets involved)."""

from __future__ import annotations

from datetime import date

import pytest

from lifescope.config import Settings
from lifescope.storage import Database
from lifescope.web import api

# The seeded corpus lives in [2026-06-10 .. 2026-06-12]; pin "today" so presets
# resolve deterministically around it.
SEED_TODAY = date(2026, 6, 12)
SEED_RANGE = {"start": "2026-06-10", "end": "2026-06-12"}


def test_report_payload_matches_build_report_shape(seeded_db: Database) -> None:
    payload = api.report_payload(seeded_db, dict(SEED_RANGE))
    # Every documented top-level key plus the API-added "presets".
    for key in (
        "meta", "overview", "time_breakdown", "dopamine", "daily_focus",
        "hourly_focus", "top_activities", "apps", "alerts", "health",
        "insights", "timeline", "dropped_frames", "discipline_score", "presets",
    ):
        assert key in payload
    assert payload["overview"]["screenshots"] == 7
    assert payload["overview"]["total_minutes"] == 80
    assert isinstance(payload["presets"], list) and payload["presets"]


def test_report_payload_is_json_native(seeded_db: Database) -> None:
    import json

    payload = api.report_payload(seeded_db, dict(SEED_RANGE))
    # Round-trips without a custom encoder.
    assert json.loads(json.dumps(payload))["overview"]["screenshots"] == 7


def test_bad_preset_raises_apierror(seeded_db: Database) -> None:
    with pytest.raises(api.ApiError):
        api.report_payload(seeded_db, {"preset": "not-a-preset"})


def test_bad_date_raises_apierror(seeded_db: Database) -> None:
    with pytest.raises(api.ApiError):
        api.report_payload(seeded_db, {"date": "definitely-not-a-date"})


def test_preset_resolution_today(seeded_db: Database) -> None:
    spec = api._resolve({"preset": "today"}, today=SEED_TODAY)
    assert spec.kind == "day"
    assert spec.as_params() == ("2026-06-12", "2026-06-12")


def test_preset_resolution_week(seeded_db: Database) -> None:
    spec = api._resolve({"preset": "week"}, today=SEED_TODAY)
    assert spec.kind == "week"
    start, end = spec.as_params()
    assert start <= "2026-06-12" <= end


def test_preset_resolution_7d_span(seeded_db: Database) -> None:
    spec = api._resolve({"preset": "7d"}, today=SEED_TODAY)
    start, end = spec.as_params()
    assert start == "2026-06-06"
    assert end == "2026-06-12"


def test_streaks_payload_structure(seeded_db: Database) -> None:
    payload = api.streaks_payload(seeded_db)
    assert "days" in payload
    assert "current_streak" in payload
    assert "longest_streak" in payload
    assert all({"date", "avg_focus", "alerts"} <= set(d) for d in payload["days"])


# ── captures (drill-down) ─────────────────────────────────────────────────────
def test_captures_payload_for_activity(seeded_db: Database) -> None:
    params = {**SEED_RANGE, "activity": "Scrolling feed"}
    payload = api.captures_payload(seeded_db, params)
    assert payload["kind"] == "activity"
    assert payload["count"] == 3
    assert payload["total_minutes"] == 40
    assert "estimation" in payload


def test_captures_payload_for_app(seeded_db: Database) -> None:
    params = {**SEED_RANGE, "app": "Twitter"}
    payload = api.captures_payload(seeded_db, params)
    assert payload["kind"] == "app"
    assert payload["count"] == 2


def test_captures_payload_requires_a_selector(seeded_db: Database) -> None:
    with pytest.raises(api.ApiError):
        api.captures_payload(seeded_db, dict(SEED_RANGE))


def test_captures_payload_rejects_both_selectors(seeded_db: Database) -> None:
    params = {**SEED_RANGE, "activity": "x", "app": "y"}
    with pytest.raises(api.ApiError):
        api.captures_payload(seeded_db, params)


def test_captures_payload_is_json_native(seeded_db: Database) -> None:
    import json

    params = {**SEED_RANGE, "activity": "Scrolling feed"}
    payload = api.captures_payload(seeded_db, params)
    assert json.loads(json.dumps(payload))["count"] == 3


def test_status_payload_not_running_without_heartbeat(tmp_path) -> None:
    settings = _settings_with_data_dir(tmp_path)
    payload = api.status_payload(settings)
    assert payload["running"] is False
    assert payload["stale"] is True


def test_meta_payload_reports_version_and_intervals(tmp_path) -> None:
    settings = _settings_with_data_dir(tmp_path)
    payload = api.meta_payload(settings)
    assert "version" in payload
    assert payload["min_interval_minutes"] >= 1
    assert payload["max_interval_minutes"] >= payload["min_interval_minutes"]


# ── helpers ──────────────────────────────────────────────────────────────────
def _settings_with_data_dir(tmp_path) -> Settings:
    import os

    os.environ.setdefault("OPENROUTER_KEYS", "sk-or-test|t")
    os.environ["DATA_DIR"] = str(tmp_path)
    return Settings.from_env()
