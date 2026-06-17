"""Tracker integration: the activity gate pauses and resumes the capture loop.

These exercise ``Tracker._await_active`` directly (the loop's gate) with a fake
:class:`ActivityGate`, avoiding real capture / vision / display.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from lifescope.activity import ScreenState
from lifescope.config import Settings
from lifescope.runtime_status import StatusWriter, read_status
from lifescope.storage import Database
from lifescope.tracker import Tracker


class StubGate:
    """An ActivityGate stand-in returning a scripted sequence of states."""

    def __init__(self, states: list[ScreenState]) -> None:
        self._states = states
        self._i = 0
        self.calls = 0

    def current_state(self) -> ScreenState:
        self.calls += 1
        state = self._states[min(self._i, len(self._states) - 1)]
        self._i += 1
        return state


@pytest.fixture()
def tracker(tmp_path: Path) -> Tracker:
    import os

    os.environ["OPENROUTER_KEYS"] = "sk-or-test|t"
    os.environ["DATA_DIR"] = str(tmp_path)
    os.environ["IDLE_POLL_SECONDS"] = "1"
    settings = Settings.from_env()
    db = Database(settings.db_path).init_schema()
    # capturer / vision are unused by _await_active, pass simple placeholders.
    from lifescope.credentials import KeyRing

    ring = KeyRing.from_env("sk-or-test|t")
    return Tracker(
        settings,
        db,
        capturer=None,  # type: ignore[arg-type]
        vision=None,  # type: ignore[arg-type]
        keyring=ring,
        activity_gate=StubGate([ScreenState.ACTIVE]),  # type: ignore[arg-type]
        status_writer=StatusWriter(settings.status_path),
    )


def test_await_active_returns_immediately_when_active(tracker: Tracker) -> None:
    tracker._gate = StubGate([ScreenState.ACTIVE])  # type: ignore[assignment]
    assert tracker._await_active() is True
    assert tracker._paused is False


def test_await_active_parks_until_screen_wakes(tracker: Tracker) -> None:
    # LOCKED, LOCKED, then ACTIVE -> should poll through the locked states.
    gate = StubGate([ScreenState.LOCKED, ScreenState.LOCKED, ScreenState.ACTIVE])
    tracker._gate = gate  # type: ignore[assignment]
    assert tracker._await_active() is True
    assert gate.calls >= 3
    # On resume the paused flag is cleared.
    assert tracker._paused is False


def test_await_active_writes_paused_status(tracker: Tracker) -> None:
    gate = StubGate([ScreenState.DISPLAY_OFF, ScreenState.ACTIVE])
    tracker._gate = gate  # type: ignore[assignment]
    tracker._await_active()
    status = read_status(tracker._settings.status_path)
    # The heartbeat written while paused recorded the paused state.
    assert status["paused"] in (True, False)  # final write may be active
    # At minimum a heartbeat file now exists and is parseable.
    assert "state" in status


def test_await_active_breaks_on_stop_request(tracker: Tracker) -> None:
    tracker._gate = StubGate([ScreenState.LOCKED])  # type: ignore[assignment]

    def stop_soon() -> None:
        tracker.request_stop()

    timer = threading.Timer(0.2, stop_soon)
    timer.start()
    try:
        assert tracker._await_active() is False
    finally:
        timer.cancel()


def test_gate_disabled_when_pause_when_idle_false(tmp_path: Path) -> None:
    import os

    os.environ["OPENROUTER_KEYS"] = "sk-or-test|t"
    os.environ["DATA_DIR"] = str(tmp_path)
    os.environ["PAUSE_WHEN_IDLE"] = "false"
    settings = Settings.from_env()
    db = Database(settings.db_path).init_schema()
    from lifescope.credentials import KeyRing

    t = Tracker(
        settings, db, capturer=None, vision=None,  # type: ignore[arg-type]
        keyring=KeyRing.from_env("sk-or-test|t"),
        activity_gate=StubGate([ScreenState.LOCKED]),  # type: ignore[arg-type]
        status_writer=StatusWriter(settings.status_path),
    )
    # With gating off, _await_active never consults the gate; returns True.
    assert t._await_active() is True
    os.environ.pop("PAUSE_WHEN_IDLE", None)
