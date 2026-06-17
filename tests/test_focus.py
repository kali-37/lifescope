"""Tests for focused-monitor detection.

``FocusDetector`` shells out to ``hyprctl monitors -j``; we inject a fake runner
so the focused output is resolved without a real compositor.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from lifescope.activity import ProbeResult
from lifescope.focus import FocusDetector, FocusedMonitor


class FakeRunner:
    """A scriptable command runner keyed by the first arg of each command."""

    def __init__(self, responses: dict[str, ProbeResult]) -> None:
        self._responses = responses
        self.calls: list[list[str]] = []

    def __call__(self, cmd: Sequence[str]) -> ProbeResult:
        self.calls.append(list(cmd))
        return self._responses.get(cmd[0], ProbeResult.failed())


def _hypr(monitors: list[dict]) -> ProbeResult:
    return ProbeResult(stdout=json.dumps(monitors), ok=True)


def _detector(responses: dict[str, ProbeResult]) -> FocusDetector:
    return FocusDetector(runner=FakeRunner(responses))


# ── Happy path ────────────────────────────────────────────────────────────────
def test_returns_focused_monitor() -> None:
    d = _detector(
        {
            "hyprctl": _hypr(
                [
                    {"id": 0, "name": "eDP-1", "x": 1630, "y": 20,
                     "width": 2880, "height": 1800, "scale": 2.0, "focused": True},
                    {"id": 1, "name": "DP-3", "x": 0, "y": 0,
                     "width": 1600, "height": 900, "scale": 1.0, "focused": False},
                ]
            )
        }
    )
    mon = d.focused_monitor()
    assert mon == FocusedMonitor(
        monitor_id=0, name="eDP-1", x=1630, y=20, width=1440, height=900
    )
    # HiDPI physical 2880×1800 @2.0 → logical 1440×900 (the space mss reports).
    assert mon is not None and mon.size == (1440, 900)


def test_focused_output_name_shortcut() -> None:
    d = _detector(
        {"hyprctl": _hypr([{"id": 3, "name": "HDMI-A-1", "width": 1920,
                            "height": 1080, "scale": 1.0, "focused": True}])}
    )
    assert d.focused_output_name() == "HDMI-A-1"


def test_picks_the_one_with_focused_true() -> None:
    d = _detector(
        {
            "hyprctl": _hypr(
                [
                    {"id": 0, "name": "A", "width": 1920, "height": 1080,
                     "scale": 1.0, "focused": False},
                    {"id": 1, "name": "B", "width": 1280, "height": 1024,
                     "scale": 1.0, "focused": True},
                ]
            )
        }
    )
    mon = d.focused_monitor()
    assert mon is not None and mon.name == "B"


# ── Fail-open behaviour ───────────────────────────────────────────────────────
def test_none_when_hyprctl_missing() -> None:
    # No hyprctl response → runner returns failed() → detector yields None.
    d = _detector({})
    assert d.focused_monitor() is None
    assert d.focused_output_name() is None


def test_none_when_no_monitor_focused() -> None:
    d = _detector(
        {"hyprctl": _hypr([{"id": 0, "name": "A", "width": 800,
                            "height": 600, "scale": 1.0, "focused": False}])}
    )
    assert d.focused_monitor() is None


def test_none_on_unparseable_json() -> None:
    d = _detector({"hyprctl": ProbeResult(stdout="not json{", ok=True)})
    assert d.focused_monitor() is None


def test_none_when_focused_monitor_missing_name() -> None:
    d = _detector(
        {"hyprctl": _hypr([{"id": 0, "width": 800, "height": 600,
                            "scale": 1.0, "focused": True}])}
    )
    assert d.focused_monitor() is None


def test_default_scale_when_absent() -> None:
    # Missing scale → treated as 1.0, logical == physical.
    d = _detector(
        {"hyprctl": _hypr([{"id": 2, "name": "X", "width": 1366,
                            "height": 768, "focused": True}])}
    )
    mon = d.focused_monitor()
    assert mon is not None and mon.size == (1366, 768)
