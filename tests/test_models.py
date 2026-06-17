"""Tests for lifescope.models: enum coercion, Analysis.from_api, Snapshot.to_row."""

from __future__ import annotations

import json
from datetime import datetime

from lifescope.models import Analysis, Category, Dopamine, Snapshot


# ── Category.coerce ───────────────────────────────────────────────────────────
class TestCategoryCoerce:
    def test_valid_values(self) -> None:
        assert Category.coerce("deep_work") is Category.DEEP_WORK
        assert Category.coerce("LEARNING") is Category.LEARNING
        assert Category.coerce("  Distraction ") is Category.DISTRACTION

    def test_passthrough_enum(self) -> None:
        assert Category.coerce(Category.BREAK) is Category.BREAK

    def test_invalid_falls_back_to_break(self) -> None:
        assert Category.coerce("nonsense") is Category.BREAK
        assert Category.coerce(None) is Category.BREAK
        assert Category.coerce(123) is Category.BREAK


# ── Dopamine.coerce ───────────────────────────────────────────────────────────
class TestDopamineCoerce:
    def test_valid_values(self) -> None:
        assert Dopamine.coerce("low") is Dopamine.LOW
        assert Dopamine.coerce("HIGH") is Dopamine.HIGH
        assert Dopamine.coerce(" Medium ") is Dopamine.MEDIUM

    def test_passthrough_enum(self) -> None:
        assert Dopamine.coerce(Dopamine.HIGH) is Dopamine.HIGH

    def test_invalid_falls_back_to_medium(self) -> None:
        assert Dopamine.coerce("ultra") is Dopamine.MEDIUM
        assert Dopamine.coerce(None) is Dopamine.MEDIUM


# ── Analysis.from_api ─────────────────────────────────────────────────────────
class TestAnalysisFromApi:
    def test_well_formed_payload(self) -> None:
        data = {
            "activity": "Writing code",
            "category": "deep_work",
            "dopamine_level": "low",
            "focus_score": 88,
            "app_name": "VSCode",
            "details": "Editing a Python module",
            "discipline_alert": False,
            "tags": ["python", "coding"],
        }
        a = Analysis.from_api(data, raw="{...}")
        assert a.activity == "Writing code"
        assert a.category is Category.DEEP_WORK
        assert a.dopamine_level is Dopamine.LOW
        assert a.focus_score == 88
        assert a.app_name == "VSCode"
        assert a.discipline_alert is False
        assert a.tags == ["python", "coding"]
        assert a.parse_error is False
        assert a.raw_response == "{...}"

    def test_bad_category_becomes_break(self) -> None:
        a = Analysis.from_api({"category": "wat"})
        assert a.category is Category.BREAK

    def test_bad_dopamine_becomes_medium(self) -> None:
        a = Analysis.from_api({"dopamine_level": "explosive"})
        assert a.dopamine_level is Dopamine.MEDIUM

    def test_missing_fields_use_defaults(self) -> None:
        a = Analysis.from_api({})
        assert a.activity == "unknown"
        assert a.app_name == "unknown"
        assert a.details == ""
        assert a.category is Category.BREAK
        assert a.dopamine_level is Dopamine.MEDIUM
        assert a.focus_score == 0
        assert a.discipline_alert is False
        assert a.tags == []

    def test_focus_score_clamped_high(self) -> None:
        assert Analysis.from_api({"focus_score": 250}).focus_score == 100

    def test_focus_score_clamped_low(self) -> None:
        assert Analysis.from_api({"focus_score": -40}).focus_score == 0

    def test_focus_score_float_rounds(self) -> None:
        assert Analysis.from_api({"focus_score": 72.6}).focus_score == 73

    def test_focus_score_string_numeric(self) -> None:
        assert Analysis.from_api({"focus_score": "55"}).focus_score == 55

    def test_focus_score_garbage_becomes_zero(self) -> None:
        assert Analysis.from_api({"focus_score": "abc"}).focus_score == 0
        assert Analysis.from_api({"focus_score": None}).focus_score == 0

    def test_activity_truncated_to_200(self) -> None:
        a = Analysis.from_api({"activity": "x" * 500})
        assert len(a.activity) == 200

    def test_app_name_truncated_to_120(self) -> None:
        a = Analysis.from_api({"app_name": "y" * 500})
        assert len(a.app_name) == 120

    def test_details_truncated_to_500(self) -> None:
        a = Analysis.from_api({"details": "z" * 1000})
        assert len(a.details) == 500

    def test_tags_truncated_per_item_and_count(self) -> None:
        a = Analysis.from_api({"tags": ["t" * 100 for _ in range(20)]})
        assert len(a.tags) == 6  # at most 6 tags
        assert all(len(t) == 40 for t in a.tags)  # each truncated to 40

    def test_non_list_tags_coerced_to_single_item_list(self) -> None:
        a = Analysis.from_api({"tags": "solo"})
        assert a.tags == ["solo"]

    def test_none_tags_becomes_empty_list(self) -> None:
        a = Analysis.from_api({"tags": None})
        assert a.tags == []

    def test_discipline_alert_truthy_coercion(self) -> None:
        assert Analysis.from_api({"discipline_alert": 1}).discipline_alert is True
        assert Analysis.from_api({"discipline_alert": "yes"}).discipline_alert is True
        assert Analysis.from_api({"discipline_alert": 0}).discipline_alert is False


# ── Analysis.parse_failure ────────────────────────────────────────────────────
class TestParseFailure:
    def test_parse_failure_flags_and_sentinels(self) -> None:
        a = Analysis.parse_failure(raw="garbled output")
        assert a.parse_error is True
        assert a.category is Category.BREAK
        assert a.dopamine_level is Dopamine.MEDIUM
        assert a.focus_score == 0
        assert a.discipline_alert is False
        assert a.tags == []
        assert a.raw_response == "garbled output"
        assert a.activity == "unparseable response"

    def test_parse_failure_accepts_none_raw(self) -> None:
        a = Analysis.parse_failure(raw=None)
        assert a.raw_response is None
        assert a.parse_error is True


# ── Snapshot.to_row ───────────────────────────────────────────────────────────
class TestSnapshotToRow:
    def _snapshot(self, **overrides) -> Snapshot:
        analysis = overrides.pop("analysis", None) or Analysis(
            activity="Writing code",
            category=Category.DEEP_WORK,
            dopamine_level=Dopamine.LOW,
            focus_score=88,
            app_name="VSCode",
            details="Editing module",
            discipline_alert=True,
            tags=["python", "coding"],
            parse_error=False,
            raw_response="raw-json",
        )
        defaults = {
            "timestamp": datetime(2026, 6, 14, 9, 30, 15),
            "monitor_index": 2,
            "analysis": analysis,
            "session_id": "sess-1",
            "interval_minutes": 10,
            "screenshot_path": "/tmp/shot.jpg",
        }
        defaults.update(overrides)
        return Snapshot(**defaults)

    def test_row_keys_match_schema_columns(self) -> None:
        row = self._snapshot().to_row()
        expected_keys = {
            "timestamp", "date", "hour", "monitor_index", "screenshot_path",
            "activity", "category", "dopamine_level", "focus_score", "app_name",
            "details", "discipline_alert", "tags", "interval_minutes",
            "parse_error", "is_idle", "session_id", "raw_response",
        }
        assert set(row.keys()) == expected_keys

    def test_is_idle_defaults_to_zero_and_serializes_as_int(self) -> None:
        row = self._snapshot().to_row()
        assert row["is_idle"] == 0
        assert isinstance(row["is_idle"], int)

    def test_is_idle_true_serializes_as_one(self) -> None:
        row = self._snapshot(is_idle=True).to_row()
        assert row["is_idle"] == 1

    def test_row_values(self) -> None:
        row = self._snapshot().to_row()
        assert row["timestamp"] == "2026-06-14 09:30:15"
        assert row["date"] == "2026-06-14"
        assert row["hour"] == 9
        assert row["monitor_index"] == 2
        assert row["category"] == "deep_work"  # enum -> .value
        assert row["dopamine_level"] == "low"
        assert row["focus_score"] == 88
        assert row["app_name"] == "VSCode"
        assert row["discipline_alert"] == 1  # bool -> int
        assert row["parse_error"] == 0
        assert row["session_id"] == "sess-1"
        assert row["interval_minutes"] == 10
        assert row["screenshot_path"] == "/tmp/shot.jpg"
        assert row["raw_response"] == "raw-json"

    def test_tags_serialized_as_json(self) -> None:
        row = self._snapshot().to_row()
        assert row["tags"] == json.dumps(["python", "coding"])
        assert json.loads(row["tags"]) == ["python", "coding"]

    def test_parse_error_and_alert_flags_as_ints(self) -> None:
        analysis = Analysis.parse_failure(raw=None)
        row = self._snapshot(analysis=analysis).to_row()
        assert row["parse_error"] == 1
        assert row["discipline_alert"] == 0
        assert isinstance(row["parse_error"], int)
        assert isinstance(row["discipline_alert"], int)
