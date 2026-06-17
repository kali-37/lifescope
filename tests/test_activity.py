"""Tests for the screen-state activity gate.

The gate shells out to ``loginctl`` / ``hyprctl`` / ``xset``; here we inject a
fake runner so every state is reproducible without a real display.
"""

from __future__ import annotations

from collections.abc import Sequence

from lifescope.activity import ActivityGate, ProbeResult, ScreenState


class FakeRunner:
    """A scriptable command runner keyed by the first arg of each command."""

    def __init__(self, responses: dict[str, ProbeResult]) -> None:
        self._responses = responses
        self.calls: list[list[str]] = []

    def __call__(self, cmd: Sequence[str]) -> ProbeResult:
        self.calls.append(list(cmd))
        return self._responses.get(cmd[0], ProbeResult.failed())


def _loginctl(*, locked: str = "no", idle: str = "no", active: str = "yes") -> ProbeResult:
    text = f"LockedHint={locked}\nIdleHint={idle}\nActive={active}\n"
    return ProbeResult(stdout=text, ok=True)


def _hypr(states: list[bool]) -> ProbeResult:
    import json

    monitors = [{"name": f"M{i}", "dpmsStatus": s, "disabled": False} for i, s in enumerate(states)]
    return ProbeResult(stdout=json.dumps(monitors), ok=True)


def gate(responses: dict[str, ProbeResult], *, hyprland: bool = True) -> ActivityGate:
    return ActivityGate(runner=FakeRunner(responses), enable_hyprland=hyprland)


# ── State resolution ──────────────────────────────────────────────────────────
def test_active_when_unlocked_and_displays_on() -> None:
    g = gate({"loginctl": _loginctl(), "hyprctl": _hypr([True, True])})
    assert g.current_state() is ScreenState.ACTIVE
    assert g.current_state().should_capture is True


def test_locked_takes_priority_over_everything() -> None:
    g = gate({"loginctl": _loginctl(locked="yes"), "hyprctl": _hypr([True])})
    state = g.current_state()
    assert state is ScreenState.LOCKED
    assert state.should_capture is False


def test_display_off_when_all_monitors_dpms_off() -> None:
    g = gate({"loginctl": _loginctl(), "hyprctl": _hypr([False, False])})
    state = g.current_state()
    assert state is ScreenState.DISPLAY_OFF
    assert state.should_capture is False


def test_one_monitor_on_is_still_active() -> None:
    g = gate({"loginctl": _loginctl(), "hyprctl": _hypr([False, True])})
    assert g.current_state() is ScreenState.ACTIVE


def test_idle_hint_reported_when_powered_and_unlocked() -> None:
    g = gate({"loginctl": _loginctl(idle="yes"), "hyprctl": _hypr([True])})
    state = g.current_state()
    assert state is ScreenState.IDLE
    # Idle still captures — the user may simply be reading.
    assert state.should_capture is True


# ── Fail-open behaviour ───────────────────────────────────────────────────────
def test_fails_open_to_active_when_all_probes_unavailable() -> None:
    g = gate({}, hyprland=False)  # nothing responds
    assert g.current_state() is ScreenState.ACTIVE


def test_unparseable_hyprland_is_ignored_not_crashing() -> None:
    g = gate(
        {"loginctl": _loginctl(), "hyprctl": ProbeResult(stdout="not json", ok=True)},
    )
    # Falls through to xset (also absent) -> not off -> ACTIVE.
    assert g.current_state() is ScreenState.ACTIVE


def test_hyprland_disabled_skips_hyprctl_probe() -> None:
    runner = FakeRunner({"loginctl": _loginctl()})
    g = ActivityGate(runner=runner, enable_hyprland=False)
    g.current_state()
    assert all(call[0] != "hyprctl" for call in runner.calls)


def test_xset_monitor_off_detected_under_x11() -> None:
    xset_out = "  DPMS is Enabled\n  Monitor is Off\n"
    g = gate(
        {"loginctl": _loginctl(), "xset": ProbeResult(stdout=xset_out, ok=True)},
        hyprland=False,
    )
    assert g.current_state() is ScreenState.DISPLAY_OFF


def test_xset_monitor_on_is_active() -> None:
    xset_out = "  DPMS is Enabled\n  Monitor is On\n"
    g = gate(
        {"loginctl": _loginctl(), "xset": ProbeResult(stdout=xset_out, ok=True)},
        hyprland=False,
    )
    assert g.current_state() is ScreenState.ACTIVE
