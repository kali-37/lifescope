"""Tests for lifescope.config: env parsing helpers, overrides, and validation."""

from __future__ import annotations

import pytest

from lifescope.config import Settings, _env_bool, _env_int, _env_str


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
