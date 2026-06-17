"""Tests for lifescope.config: env parsing helpers, overrides, and validation."""

from __future__ import annotations

from datetime import time

import pytest

from lifescope.config import (
    Settings,
    _env_bool,
    _env_float,
    _env_int,
    _env_str,
    _parse_csv,
    _parse_window,
    in_window,
)


# ── parsing helpers ───────────────────────────────────────────────────────────
class TestEnvHelpers:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("1", True), ("true", True), ("TRUE", True), ("Yes", True),
            ("on", True), ("y", True),
            ("0", False), ("false", False), ("no", False), ("off", False),
            ("", False), ("garbage", False),
        ],
    )
    def test_env_bool_truthiness(self, monkeypatch, raw, expected) -> None:
        monkeypatch.setenv("LS_TEST_BOOL", raw)
        assert _env_bool("LS_TEST_BOOL", default=False) is expected

    def test_env_bool_default_when_unset(self, monkeypatch) -> None:
        monkeypatch.delenv("LS_TEST_BOOL", raising=False)
        assert _env_bool("LS_TEST_BOOL", default=True) is True
        assert _env_bool("LS_TEST_BOOL", default=False) is False

    def test_env_int_parses_value(self, monkeypatch) -> None:
        monkeypatch.setenv("LS_TEST_INT", "42")
        assert _env_int("LS_TEST_INT", default=7) == 42

    def test_env_int_default_on_unset_blank_or_invalid(self, monkeypatch) -> None:
        monkeypatch.delenv("LS_TEST_INT", raising=False)
        assert _env_int("LS_TEST_INT", default=7) == 7
        monkeypatch.setenv("LS_TEST_INT", "   ")
        assert _env_int("LS_TEST_INT", default=7) == 7
        monkeypatch.setenv("LS_TEST_INT", "not-a-number")
        assert _env_int("LS_TEST_INT", default=7) == 7

    def test_env_str_default_on_unset_or_empty(self, monkeypatch) -> None:
        monkeypatch.delenv("LS_TEST_STR", raising=False)
        assert _env_str("LS_TEST_STR", default="fallback") == "fallback"
        monkeypatch.setenv("LS_TEST_STR", "")
        assert _env_str("LS_TEST_STR", default="fallback") == "fallback"
        monkeypatch.setenv("LS_TEST_STR", "value")
        assert _env_str("LS_TEST_STR", default="fallback") == "value"

    def test_env_float_parses_value(self, monkeypatch) -> None:
        monkeypatch.setenv("LS_TEST_FLOAT", "0.25")
        assert _env_float("LS_TEST_FLOAT", default=0.5) == 0.25

    def test_env_float_default_on_unset_blank_or_invalid(self, monkeypatch) -> None:
        monkeypatch.delenv("LS_TEST_FLOAT", raising=False)
        assert _env_float("LS_TEST_FLOAT", default=0.5) == 0.5
        monkeypatch.setenv("LS_TEST_FLOAT", "   ")
        assert _env_float("LS_TEST_FLOAT", default=0.5) == 0.5
        monkeypatch.setenv("LS_TEST_FLOAT", "not-a-float")
        assert _env_float("LS_TEST_FLOAT", default=0.5) == 0.5


# ── window / csv parsing helpers ──────────────────────────────────────────────
class TestParseWindow:
    def test_parses_simple_window(self) -> None:
        assert _parse_window("09:00-17:30", (time(0, 0), time(0, 0))) == (
            time(9, 0),
            time(17, 30),
        )

    def test_parses_wrapping_window(self) -> None:
        assert _parse_window("23:00-05:00", (time(0, 0), time(0, 0))) == (
            time(23, 0),
            time(5, 0),
        )

    def test_tolerates_whitespace(self) -> None:
        assert _parse_window("  23:00 - 07:00 ", (time(0, 0), time(0, 0))) == (
            time(23, 0),
            time(7, 0),
        )

    @pytest.mark.parametrize("bad", ["", "garbage", "25:00-09:00", "09:00", "9-5"])
    def test_malformed_falls_back_to_default(self, bad) -> None:
        default = (time(1, 2), time(3, 4))
        assert _parse_window(bad, default) == default


class TestInWindow:
    def test_non_wrapping_window(self) -> None:
        win = (time(9, 0), time(17, 0))
        assert in_window(time(12, 0), win) is True
        assert in_window(time(9, 0), win) is True  # inclusive start
        assert in_window(time(17, 0), win) is False  # exclusive end
        assert in_window(time(8, 59), win) is False
        assert in_window(time(20, 0), win) is False

    def test_wrapping_window(self) -> None:
        win = (time(23, 0), time(5, 0))
        assert in_window(time(23, 30), win) is True
        assert in_window(time(2, 0), win) is True
        assert in_window(time(23, 0), win) is True  # inclusive start
        assert in_window(time(5, 0), win) is False  # exclusive end
        assert in_window(time(12, 0), win) is False


class TestParseCsv:
    def test_trims_and_drops_empty(self) -> None:
        assert _parse_csv(" bank, 1password ,, signal ,") == (
            "bank",
            "1password",
            "signal",
        )

    def test_empty_string_is_empty_tuple(self) -> None:
        assert _parse_csv("") == ()


# A minimal kwargs set to construct a valid Settings directly, used to exercise
# .validate() in isolation from the environment.
def _base_kwargs(**overrides):
    kwargs = {
        "openrouter_keys_raw": "sk-a",
        "base_url": "https://example/api",
        "vision_models": ("m1", "m2"),
        "min_interval_minutes": 10,
        "max_interval_minutes": 30,
        "screenshot_quality": 85,
        "max_image_width": 1280,
        "save_screenshots": True,
        "active_monitor_only": True,
        "data_dir": __import__("pathlib").Path("/tmp/ls"),
        "screenshot_dir": __import__("pathlib").Path("/tmp/ls/shots"),
        "db_path": __import__("pathlib").Path("/tmp/ls/db.sqlite"),
        "log_path": __import__("pathlib").Path("/tmp/ls/log.log"),
        "discipline_alert_enabled": True,
        "log_level": "INFO",
        "api_timeout_seconds": 30,
        "api_max_retries": 1,
        "key_cooldown_seconds": 60.0,
    }
    kwargs.update(overrides)
    return kwargs


# ── validate() ────────────────────────────────────────────────────────────────
class TestValidate:
    def test_valid_settings_pass(self) -> None:
        Settings(**_base_kwargs()).validate()  # no raise

    def test_min_interval_below_one(self) -> None:
        with pytest.raises(ValueError, match="MIN_INTERVAL_MINUTES"):
            Settings(**_base_kwargs(min_interval_minutes=0)).validate()

    def test_max_interval_below_min(self) -> None:
        with pytest.raises(ValueError, match="MAX_INTERVAL_MINUTES"):
            Settings(**_base_kwargs(min_interval_minutes=20, max_interval_minutes=10)).validate()

    @pytest.mark.parametrize("quality", [0, 101, -5, 200])
    def test_quality_out_of_range(self, quality) -> None:
        with pytest.raises(ValueError, match="SCREENSHOT_QUALITY"):
            Settings(**_base_kwargs(screenshot_quality=quality)).validate()

    @pytest.mark.parametrize("quality", [1, 50, 100])
    def test_quality_boundaries_ok(self, quality) -> None:
        Settings(**_base_kwargs(screenshot_quality=quality)).validate()

    def test_image_width_too_small(self) -> None:
        with pytest.raises(ValueError, match="MAX_IMAGE_WIDTH"):
            Settings(**_base_kwargs(max_image_width=100)).validate()

    def test_timeout_below_one(self) -> None:
        with pytest.raises(ValueError, match="API_TIMEOUT_SECONDS"):
            Settings(**_base_kwargs(api_timeout_seconds=0)).validate()

    def test_api_max_retries_negative(self) -> None:
        with pytest.raises(ValueError, match="API_MAX_RETRIES"):
            Settings(**_base_kwargs(api_max_retries=-1)).validate()

    def test_key_cooldown_negative(self) -> None:
        with pytest.raises(ValueError, match="KEY_COOLDOWN_SECONDS"):
            Settings(**_base_kwargs(key_cooldown_seconds=-0.5)).validate()

    @pytest.mark.parametrize("tokens", [0, -100])
    def test_max_tokens_below_one(self, tokens) -> None:
        with pytest.raises(ValueError, match="MAX_TOKENS"):
            Settings(**_base_kwargs(max_tokens=tokens)).validate()


# ── from_env overrides ────────────────────────────────────────────────────────
class TestFromEnv:
    def test_env_overrides_are_applied(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("DATA_DIR", str(tmp_path / "mydata"))
        monkeypatch.setenv("MIN_INTERVAL_MINUTES", "5")
        monkeypatch.setenv("MAX_INTERVAL_MINUTES", "15")
        monkeypatch.setenv("SCREENSHOT_QUALITY", "70")
        monkeypatch.setenv("MAX_IMAGE_WIDTH", "640")
        monkeypatch.setenv("SAVE_SCREENSHOTS", "no")
        monkeypatch.setenv("DISCIPLINE_ALERT_ENABLED", "no")
        monkeypatch.setenv("VISION_MODEL", "vendor/custom-model")
        monkeypatch.setenv("OPENROUTER_KEYS", "sk-x, sk-y")
        monkeypatch.setenv("KEY_COOLDOWN_SECONDS", "90")
        monkeypatch.setenv("LOG_LEVEL", "debug")

        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")

        assert s.min_interval_minutes == 5
        assert s.max_interval_minutes == 15
        assert s.screenshot_quality == 70
        assert s.max_image_width == 640
        assert s.save_screenshots is False
        assert s.discipline_alert_enabled is False
        assert s.vision_models[0] == "vendor/custom-model"
        assert s.openrouter_keys_raw == "sk-x, sk-y"
        assert s.key_cooldown_seconds == 90.0
        assert s.log_level == "DEBUG"  # upper-cased
        # derived paths hang off DATA_DIR
        assert s.db_path == (tmp_path / "mydata" / "lifescope.db")
        assert s.screenshot_dir == (tmp_path / "mydata" / "screenshots")

    def test_custom_vision_model_dedupes_fallbacks(self, monkeypatch, tmp_path) -> None:
        # If the primary equals a built-in fallback, it must not appear twice.
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("VISION_MODEL", "google/gemma-4-26b-a4b-it:free")
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        assert s.vision_models[0] == "google/gemma-4-26b-a4b-it:free"
        assert s.vision_models.count("google/gemma-4-26b-a4b-it:free") == 1

    def test_invalid_env_raises_via_validate(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("SCREENSHOT_QUALITY", "999")
        with pytest.raises(ValueError, match="SCREENSHOT_QUALITY"):
            Settings.from_env(env_file=tmp_path / "nonexistent.env")

    def test_key_cooldown_preserves_fractional_seconds(self, monkeypatch, tmp_path) -> None:
        # Regression: KEY_COOLDOWN_SECONDS is a float; a fractional env value must
        # survive parsing instead of being dropped back to the default by int().
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("OPENROUTER_KEYS", "sk-x")
        monkeypatch.setenv("KEY_COOLDOWN_SECONDS", "60.5")
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        assert s.key_cooldown_seconds == 60.5

    def test_openrouter_api_key_fallback(self, monkeypatch, tmp_path) -> None:
        # OPENROUTER_KEYS absent -> falls back to OPENROUTER_API_KEY.
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.delenv("OPENROUTER_KEYS", raising=False)
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-single")
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        assert s.openrouter_keys_raw == "sk-single"

    def test_interval_defaults_to_fixed_cadence(self, monkeypatch, tmp_path) -> None:
        # With no interval env vars, the cadence is fixed at the configured
        # default (min == max), so each snapshot weights a known span of time.
        from lifescope.config import DEFAULT_CAPTURE_INTERVAL_MINUTES

        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("OPENROUTER_KEYS", "sk-x")
        for var in ("MIN_INTERVAL_MINUTES", "MAX_INTERVAL_MINUTES"):
            monkeypatch.delenv(var, raising=False)
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        assert s.min_interval_minutes == DEFAULT_CAPTURE_INTERVAL_MINUTES
        assert s.max_interval_minutes == DEFAULT_CAPTURE_INTERVAL_MINUTES

    def test_active_monitor_only_defaults_true(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("OPENROUTER_KEYS", "sk-x")
        monkeypatch.delenv("ACTIVE_MONITOR_ONLY", raising=False)
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        assert s.active_monitor_only is True


# ── v2 settings: validate() ───────────────────────────────────────────────────
class TestValidateV2:
    @pytest.mark.parametrize("threshold", [-0.1, 1.1, 5.0])
    def test_idle_diff_threshold_out_of_range(self, threshold) -> None:
        with pytest.raises(ValueError, match="IDLE_DIFF_THRESHOLD"):
            Settings(**_base_kwargs(idle_diff_threshold=threshold)).validate()

    @pytest.mark.parametrize("threshold", [0.0, 0.05, 1.0])
    def test_idle_diff_threshold_boundaries_ok(self, threshold) -> None:
        Settings(**_base_kwargs(idle_diff_threshold=threshold)).validate()

    def test_webcam_poll_below_one(self) -> None:
        with pytest.raises(ValueError, match="WEBCAM_POLL_SECONDS"):
            Settings(**_base_kwargs(webcam_poll_seconds=0)).validate()

    def test_webcam_index_negative(self) -> None:
        with pytest.raises(ValueError, match="WEBCAM_INDEX"):
            Settings(**_base_kwargs(webcam_index=-1)).validate()

    def test_sitting_alert_below_one(self) -> None:
        with pytest.raises(ValueError, match="SITTING_ALERT_MINUTES"):
            Settings(**_base_kwargs(sitting_alert_minutes=0)).validate()

    def test_nudge_cooldown_negative(self) -> None:
        with pytest.raises(ValueError, match="NUDGE_COOLDOWN_MINUTES"):
            Settings(**_base_kwargs(nudge_cooldown_minutes=-1)).validate()

    def test_nudge_max_per_hour_negative(self) -> None:
        with pytest.raises(ValueError, match="NUDGE_MAX_PER_HOUR"):
            Settings(**_base_kwargs(nudge_max_per_hour=-1)).validate()

    @pytest.mark.parametrize("mode", ["", "premium", "Occasional ", "always"])
    def test_premium_mode_invalid(self, mode) -> None:
        with pytest.raises(ValueError, match="PREMIUM_MODE"):
            Settings(**_base_kwargs(premium_mode=mode)).validate()

    @pytest.mark.parametrize("mode", ["off", "occasional", "everywhere"])
    def test_premium_mode_valid(self, mode) -> None:
        Settings(**_base_kwargs(premium_mode=mode)).validate()


# ── v2 settings: from_env parsing ─────────────────────────────────────────────
class TestFromEnvV2:
    def test_v2_defaults(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("OPENROUTER_KEYS", "sk-x")
        for var in (
            "IDLE_DIFF_THRESHOLD", "IDLE_SKIP_AI", "WEBCAM_ENABLED",
            "WEBCAM_POLL_SECONDS", "NUDGES_ENABLED", "NUDGE_QUIET_HOURS",
            "NIGHT_WINDOW", "CAPTURE_BLOCKLIST", "PREMIUM_MODE",
        ):
            monkeypatch.delenv(var, raising=False)
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        assert s.idle_diff_threshold == 0.05
        assert s.idle_skip_ai is True
        assert s.webcam_enabled is False
        assert s.webcam_poll_seconds == 60
        assert s.nudges_enabled is True
        assert s.nudge_quiet_hours == (time(23, 0), time(7, 0))
        assert s.night_window == (time(23, 0), time(5, 0))
        assert s.capture_blocklist == ()
        assert s.premium_mode == "off"

    def test_v2_env_overrides(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("OPENROUTER_KEYS", "sk-x")
        monkeypatch.setenv("IDLE_DIFF_THRESHOLD", "0.1")
        monkeypatch.setenv("IDLE_SKIP_AI", "false")
        monkeypatch.setenv("WEBCAM_ENABLED", "true")
        monkeypatch.setenv("WEBCAM_POLL_SECONDS", "30")
        monkeypatch.setenv("NUDGE_QUIET_HOURS", "22:30-06:15")
        monkeypatch.setenv("NIGHT_WINDOW", "00:00-06:00")
        monkeypatch.setenv("CAPTURE_BLOCKLIST", "bank, 1password")
        monkeypatch.setenv("PREMIUM_MODE", "Occasional")  # case-insensitive
        monkeypatch.setenv("PREMIUM_API_KEY", "sk-prem")
        monkeypatch.setenv("PREMIUM_MODEL", "vendor/strong-model")
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        assert s.idle_diff_threshold == 0.1
        assert s.idle_skip_ai is False
        assert s.webcam_enabled is True
        assert s.webcam_poll_seconds == 30
        assert s.nudge_quiet_hours == (time(22, 30), time(6, 15))
        assert s.night_window == (time(0, 0), time(6, 0))
        assert s.capture_blocklist == ("bank", "1password")
        assert s.premium_mode == "occasional"
        assert s.premium_enabled is True

    def test_malformed_window_env_falls_back_to_default(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("OPENROUTER_KEYS", "sk-x")
        monkeypatch.setenv("NIGHT_WINDOW", "not-a-window")
        s = Settings.from_env(env_file=tmp_path / "nonexistent.env")
        # A typo degrades to the cold-start default rather than crashing startup.
        assert s.night_window == (time(23, 0), time(5, 0))


# ── v2 settings: helper methods ───────────────────────────────────────────────
class TestSettingsHelpers:
    def test_is_blocked_app_substring_case_insensitive(self) -> None:
        s = Settings(**_base_kwargs(capture_blocklist=("bank", "1password")))
        assert s.is_blocked_app("MyBank") is True
        assert s.is_blocked_app("1Password 8") is True
        assert s.is_blocked_app("VSCode") is False

    def test_is_blocked_app_handles_none_and_empty(self) -> None:
        s = Settings(**_base_kwargs(capture_blocklist=("bank",)))
        assert s.is_blocked_app(None) is False
        assert s.is_blocked_app("") is False

    def test_is_blocked_app_empty_blocklist_never_matches(self) -> None:
        s = Settings(**_base_kwargs(capture_blocklist=()))
        assert s.is_blocked_app("anything") is False

    def test_premium_enabled_requires_mode_key_and_model(self) -> None:
        assert Settings(**_base_kwargs(premium_mode="off")).premium_enabled is False
        # mode on but missing credentials → still disabled
        assert (
            Settings(**_base_kwargs(premium_mode="occasional")).premium_enabled is False
        )
        enabled = Settings(
            **_base_kwargs(
                premium_mode="everywhere",
                premium_api_key="sk-prem",
                premium_model="vendor/strong",
            )
        )
        assert enabled.premium_enabled is True
