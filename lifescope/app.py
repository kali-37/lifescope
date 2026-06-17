"""Composition root: build fully-wired LifeScope components from settings.

Keeping construction in one place means the CLI commands (and tests) never have
to know how the pieces fit together — they ask for a :class:`Tracker` or a
:class:`Database` and get a ready-to-use object.
"""

from __future__ import annotations

from lifescope.activity import ActivityGate
from lifescope.capture import MonitorCapturer
from lifescope.config import Settings, get_settings
from lifescope.credentials import KeyRing
from lifescope.logging_setup import configure_logging
from lifescope.runtime_status import StatusWriter
from lifescope.storage import Database
from lifescope.tracker import Tracker
from lifescope.vision import OpenRouterVisionClient


def build_database(settings: Settings | None = None) -> Database:
    """Open (and migrate) the SQLite database."""
    settings = settings or get_settings()
    settings.ensure_dirs()
    return Database(settings.db_path).init_schema()


def build_keyring(settings: Settings | None = None) -> KeyRing:
    """Build the rotating key ring from configured OpenRouter keys."""
    settings = settings or get_settings()
    return KeyRing.from_env(
        settings.openrouter_keys_raw, cooldown_seconds=settings.key_cooldown_seconds
    )


def build_tracker(settings: Settings | None = None) -> Tracker:
    """Construct a ready-to-run tracker daemon and its dependencies."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, log_path=settings.log_path)
    settings.ensure_dirs()

    database = build_database(settings)
    keyring = build_keyring(settings)
    capturer = MonitorCapturer(settings)
    vision = OpenRouterVisionClient(settings, keyring)
    return Tracker(
        settings,
        database,
        capturer,
        vision,
        keyring,
        activity_gate=ActivityGate(),
        status_writer=StatusWriter(settings.status_path),
    )
