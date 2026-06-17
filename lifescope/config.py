"""Central, typed configuration for LifeScope.

All tunable values live here and are loaded from the environment (``.env``) exactly
once via :func:`get_settings`. No magic numbers are scattered across the codebase.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

# Project root = the directory that contains this package's parent.
# e.g. <repo>/lifescope/config.py -> ROOT = <repo>
ROOT_DIR = Path(__file__).resolve().parent.parent


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  TUNING KNOBS — the two things you'll most likely want to change.         ║
# ║  Edit a value here, or override it via the matching .env variable.        ║
# ╚══════════════════════════════════════════════════════════════════════════╝

# How often to capture the screen, in minutes. A *fixed* cadence by default:
# every snapshot then represents exactly this many minutes of time, which keeps
# the analytics ("how it estimates time") trivial to reason about — N snapshots
# of an activity ≈ N × this many minutes. Lower = finer detail but more API
# calls (heavier on free-tier OpenRouter keys); higher = gentler but coarser.
# Override per-run with MIN_INTERVAL_MINUTES / MAX_INTERVAL_MINUTES (set them
# equal for a fixed cadence, or different for a random interval in that range).
DEFAULT_CAPTURE_INTERVAL_MINUTES = 5

# Capture only the monitor you're actually looking at (True), or every connected
# monitor (False). True is recommended: it records one frame per tick from the
# focused screen, so an idle second monitor can't pollute analytics or double-
# count your time. Override with ACTIVE_MONITOR_ONLY=true/false.
DEFAULT_ACTIVE_MONITOR_ONLY = True


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "y"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_str(name: str, default: str) -> str:
    raw = os.getenv(name)
    return raw if raw else default


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable runtime configuration, hydrated from the environment."""

    # ── OpenRouter ────────────────────────────────────────────────────────────
    openrouter_keys_raw: str
    base_url: str
    vision_models: tuple[str, ...]  # primary first, then free fallbacks

    # ── Screenshot settings ───────────────────────────────────────────────────
    min_interval_minutes: int
    max_interval_minutes: int
    screenshot_quality: int
    max_image_width: int
    save_screenshots: bool
    # Capture only the focused monitor (the screen the user is on) rather than
    # every display. Keeps one snapshot per tick and stops an idle second monitor
    # from polluting analytics. Set false to capture all monitors.
    active_monitor_only: bool

    # ── Paths (absolute) ──────────────────────────────────────────────────────
    data_dir: Path
    screenshot_dir: Path
    db_path: Path
    log_path: Path

    # ── Behaviour ─────────────────────────────────────────────────────────────
    discipline_alert_enabled: bool
    log_level: str
    api_timeout_seconds: int
    api_max_retries: int
    key_cooldown_seconds: float

    # ── Power / activity gating ───────────────────────────────────────────────
    # When enabled, the tracker skips capture while the display is asleep or the
    # session is locked, and resumes automatically on wake. Polled at this cadence
    # while paused so resume is near-instant without busy-waiting.
    pause_when_idle: bool = True
    idle_poll_seconds: int = 20

    # ── Web dashboard ─────────────────────────────────────────────────────────
    web_host: str = "127.0.0.1"
    web_port: int = 8765

    # Per-call generation budget for the vision model.
    max_tokens: int = field(default=400)

    @classmethod
    def from_env(cls, *, env_file: Path | None = None) -> Settings:
        """Build settings from process env + ``.env`` (env vars win)."""
        load_dotenv(dotenv_path=env_file or (ROOT_DIR / ".env"), override=False)

        data_dir = Path(_env_str("DATA_DIR", str(ROOT_DIR / "data"))).expanduser()

        primary = _env_str("VISION_MODEL", "nvidia/nemotron-nano-12b-v2-vl:free")
        # Free vision fallbacks tried in order if the primary is unavailable.
        # These keep the daemon producing structured output during model churn;
        # their vision quality is weaker than the primary, so they are last resort.
        fallbacks = (
            "google/gemma-4-26b-a4b-it:free",
            "nex-agi/nex-n2-pro:free",
        )
        models = (primary, *[m for m in fallbacks if m != primary])

        settings = cls(
            openrouter_keys_raw=os.getenv("OPENROUTER_KEYS")
            or os.getenv("OPENROUTER_API_KEY")
            or "",
            base_url=_env_str(
                "OPENROUTER_BASE_URL",
                "https://openrouter.ai/api/v1/chat/completions",
            ),
            vision_models=models,
            # Fixed cadence by default (min == max → exactly N minutes between
            # captures); see DEFAULT_CAPTURE_INTERVAL_MINUTES. Set the two env
            # vars unequally for a randomised interval within the range.
            min_interval_minutes=_env_int(
                "MIN_INTERVAL_MINUTES", DEFAULT_CAPTURE_INTERVAL_MINUTES
            ),
            max_interval_minutes=_env_int(
                "MAX_INTERVAL_MINUTES", DEFAULT_CAPTURE_INTERVAL_MINUTES
            ),
            screenshot_quality=_env_int("SCREENSHOT_QUALITY", 85),
            max_image_width=_env_int("MAX_IMAGE_WIDTH", 1280),
            save_screenshots=_env_bool("SAVE_SCREENSHOTS", True),
            active_monitor_only=_env_bool(
                "ACTIVE_MONITOR_ONLY", DEFAULT_ACTIVE_MONITOR_ONLY
            ),
            data_dir=data_dir,
            screenshot_dir=data_dir / "screenshots",
            db_path=data_dir / "lifescope.db",
            log_path=data_dir / "lifescope.log",
            discipline_alert_enabled=_env_bool("DISCIPLINE_ALERT_ENABLED", True),
            log_level=_env_str("LOG_LEVEL", "INFO").upper(),
            api_timeout_seconds=_env_int("API_TIMEOUT_SECONDS", 30),
            api_max_retries=_env_int("API_MAX_RETRIES", 1),
            key_cooldown_seconds=float(_env_int("KEY_COOLDOWN_SECONDS", 60)),
            pause_when_idle=_env_bool("PAUSE_WHEN_IDLE", True),
            idle_poll_seconds=_env_int("IDLE_POLL_SECONDS", 20),
            web_host=_env_str("WEB_HOST", "127.0.0.1"),
            web_port=_env_int("WEB_PORT", 8765),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        """Fail fast on nonsensical configuration."""
        if self.min_interval_minutes < 1:
            raise ValueError("MIN_INTERVAL_MINUTES must be >= 1")
        if self.max_interval_minutes < self.min_interval_minutes:
            raise ValueError("MAX_INTERVAL_MINUTES must be >= MIN_INTERVAL_MINUTES")
        if not 1 <= self.screenshot_quality <= 100:
            raise ValueError("SCREENSHOT_QUALITY must be in 1..100")
        if self.max_image_width < 320:
            raise ValueError("MAX_IMAGE_WIDTH must be >= 320")
        if self.api_timeout_seconds < 1:
            raise ValueError("API_TIMEOUT_SECONDS must be >= 1")
        if self.idle_poll_seconds < 1:
            raise ValueError("IDLE_POLL_SECONDS must be >= 1")
        if not 1 <= self.web_port <= 65535:
            raise ValueError("WEB_PORT must be in 1..65535")

    @property
    def status_path(self) -> Path:
        """Path to the daemon heartbeat the web dashboard reads."""
        return self.data_dir / "status.json"

    def ensure_dirs(self) -> None:
        """Create the data/screenshot directories if missing (idempotent)."""
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide singleton settings instance."""
    return Settings.from_env()
