"""Tracker capture integration: one snapshot per tick from the active monitor.

Exercises ``Tracker._tick`` with fake capturer + vision so no real display or
API is touched. The key contract: with ``active_monitor_only`` on, a tick calls
``capture_active`` and stores exactly one snapshot — no double-counting.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from lifescope.config import Settings
from lifescope.credentials import KeyRing
from lifescope.models import Analysis, Category, Dopamine, MonitorFrame
from lifescope.runtime_status import StatusWriter
from lifescope.storage import Database
from lifescope.tracker import Tracker


class FakeCapturer:
    """Records which capture method the tracker invoked and returns N frames."""

    def __init__(self, frames: list[MonitorFrame]) -> None:
        self._frames = frames
        self.active_calls = 0
        self.all_calls = 0

    def capture_active(self, *, when: datetime | None = None) -> list[MonitorFrame]:
        self.active_calls += 1
        return self._frames

    def capture_all(self, *, when: datetime | None = None) -> list[MonitorFrame]:
        self.all_calls += 1
        return self._frames


class FakeVision:
    def __init__(self) -> None:
        self.calls = 0

    def analyze(self, image_b64: str) -> Analysis:
        self.calls += 1
        return Analysis(
            activity="writing code",
            category=Category.DEEP_WORK,
            dopamine_level=Dopamine.LOW,
            focus_score=88,
            app_name="VS Code",
            details="editing tracker.py",
            discipline_alert=False,
            tags=["coding"],
        )


def _frame(index: int, *, changed_fraction: float | None = None) -> MonitorFrame:
    return MonitorFrame(
        monitor_index=index,
        width=1280,
        height=720,
        image_b64="x",
        saved_path=None,
        changed_fraction=changed_fraction,
    )


def _tracker(
    tmp_path: Path,
    *,
    active_only: bool,
    frames: list[MonitorFrame],
    idle_skip_ai: bool | None = None,
):
    os.environ["OPENROUTER_KEYS"] = "sk-or-test|t"
    os.environ["DATA_DIR"] = str(tmp_path)
    os.environ["ACTIVE_MONITOR_ONLY"] = "true" if active_only else "false"
    if idle_skip_ai is None:
        os.environ.pop("IDLE_SKIP_AI", None)
    else:
        os.environ["IDLE_SKIP_AI"] = "true" if idle_skip_ai else "false"
    settings = Settings.from_env()
    db = Database(settings.db_path).init_schema()
    cap = FakeCapturer(frames)
    vision = FakeVision()
    t = Tracker(
        settings,
        db,
        capturer=cap,  # type: ignore[arg-type]
        vision=vision,  # type: ignore[arg-type]
        keyring=KeyRing.from_env("sk-or-test|t"),
        status_writer=StatusWriter(settings.status_path),
    )
    return t, db, cap, vision, settings


def test_tick_active_only_stores_one_snapshot(tmp_path: Path) -> None:
    t, db, cap, vision, settings = _tracker(tmp_path, active_only=True, frames=[_frame(1)])
    t._tick()

    assert cap.active_calls == 1
    assert cap.all_calls == 0
    assert vision.calls == 1
    rows = db.raw_rows("1970-01-01", "2999-01-01")
    assert len(rows) == 1
    # First snapshot is weighted by the configured interval, not zero.
    assert rows[0]["interval_minutes"] == settings.min_interval_minutes
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)


def test_tick_all_monitors_when_flag_off(tmp_path: Path) -> None:
    frames = [_frame(0), _frame(1)]
    t, db, cap, vision, _ = _tracker(tmp_path, active_only=False, frames=frames)
    t._tick()

    assert cap.all_calls == 1
    assert cap.active_calls == 0
    assert vision.calls == 2
    rows = db.raw_rows("1970-01-01", "2999-01-01")
    assert len(rows) == 2  # legacy behaviour: one row per monitor
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)


def test_tick_empty_capture_stores_nothing(tmp_path: Path) -> None:
    t, db, cap, vision, _ = _tracker(tmp_path, active_only=True, frames=[])
    t._tick()

    assert vision.calls == 0
    assert db.raw_rows("1970-01-01", "2999-01-01") == []
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)


# ── screen-diff idle gate ──────────────────────────────────────────────────────
def test_static_frame_skips_vision_and_stores_idle(tmp_path: Path) -> None:
    # changed_fraction 0.0 < default IDLE_DIFF_THRESHOLD (0.05) → idle.
    frame = _frame(1, changed_fraction=0.0)
    t, db, cap, vision, settings = _tracker(tmp_path, active_only=True, frames=[frame])
    t._tick()

    assert vision.calls == 0  # the whole point: no paid call on a static screen
    rows = db.raw_rows("1970-01-01", "2999-01-01")
    assert len(rows) == 1
    assert rows[0]["is_idle"] == 1
    # An idle frame skips analysis but must still account for the time it covers.
    assert rows[0]["interval_minutes"] == settings.min_interval_minutes
    assert db.idle_count("1970-01-01", "2999-01-01") == 1
    # Idle rows are excluded from the activity roll-ups.
    assert db.overview_totals("1970-01-01", "2999-01-01")["screenshots"] == 0
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)


def test_changed_frame_calls_vision(tmp_path: Path) -> None:
    frame = _frame(1, changed_fraction=0.5)  # well above threshold
    t, db, cap, vision, _ = _tracker(tmp_path, active_only=True, frames=[frame])
    t._tick()

    assert vision.calls == 1
    rows = db.raw_rows("1970-01-01", "2999-01-01")
    assert len(rows) == 1
    assert rows[0]["is_idle"] == 0
    assert db.idle_count("1970-01-01", "2999-01-01") == 0
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)


def test_first_frame_unknown_change_calls_vision(tmp_path: Path) -> None:
    # changed_fraction None (first capture of a monitor) must never be treated idle.
    frame = _frame(1, changed_fraction=None)
    t, db, cap, vision, _ = _tracker(tmp_path, active_only=True, frames=[frame])
    t._tick()

    assert vision.calls == 1
    assert db.raw_rows("1970-01-01", "2999-01-01")[0]["is_idle"] == 0
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)


def test_idle_skip_disabled_always_calls_vision(tmp_path: Path) -> None:
    frame = _frame(1, changed_fraction=0.0)  # static, but gate disabled
    t, db, cap, vision, _ = _tracker(
        tmp_path, active_only=True, frames=[frame], idle_skip_ai=False
    )
    t._tick()

    assert vision.calls == 1  # gate off → model is consulted even on a static screen
    assert db.raw_rows("1970-01-01", "2999-01-01")[0]["is_idle"] == 0
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)
    os.environ.pop("IDLE_SKIP_AI", None)


def test_idle_and_active_monitors_independent_in_one_tick(tmp_path: Path) -> None:
    # Multi-monitor tick: one static screen (idle), one active (analysed).
    frames = [_frame(0, changed_fraction=0.0), _frame(1, changed_fraction=0.8)]
    t, db, cap, vision, _ = _tracker(tmp_path, active_only=False, frames=frames)
    t._tick()

    assert vision.calls == 1  # only the changed monitor hit the model
    rows = {r["monitor_index"]: r for r in db.raw_rows("1970-01-01", "2999-01-01")}
    assert rows[0]["is_idle"] == 1
    assert rows[1]["is_idle"] == 0
    assert db.idle_count("1970-01-01", "2999-01-01") == 1
    os.environ.pop("ACTIVE_MONITOR_ONLY", None)
