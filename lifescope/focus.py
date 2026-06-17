"""Which monitor is the user actually looking at right now?

LifeScope captures only the *focused* output so analytics reflect the screen the
user is working on — not a second monitor sitting on a black screen or a parked
video. This module answers "which output has input focus?" and hands the answer
to :class:`~lifescope.capture.MonitorCapturer`.

Detection is Wayland/Hyprland-first (``hyprctl monitors -j`` exposes a per-output
``focused`` flag), reusing the same fail-open subprocess runner as
:mod:`lifescope.activity`. When ``hyprctl`` is unavailable or unparseable the
detector returns ``None`` and the capturer falls back to the primary monitor, so
a non-Hyprland host still records something sensible rather than nothing.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from lifescope.activity import CommandRunner, ProbeResult, default_runner
from lifescope.logging_setup import get_logger
from lifescope.wayland_env import capture_environ

log = get_logger("focus")


def _signature_aware_runner(cmd: Sequence[str]) -> ProbeResult:
    """Default runner that patches a live Hyprland signature into the env.

    The systemd unit pins a signature that goes stale every login; without this
    ``hyprctl`` fails and focus detection silently dies. Resolving the live
    signature at call time keeps it working across sessions.
    """
    return default_runner(cmd, env=capture_environ())


@dataclass(frozen=True, slots=True)
class FocusedMonitor:
    """The output that currently has input focus, with its logical geometry.

    Geometry is in *logical* pixels (Hyprland's physical ``width``/``height``
    divided by ``scale``), which is the coordinate space ``mss`` reports — this
    lets the capturer match the focused output to an ``mss`` monitor entry when it
    has to fall back from ``grim`` to ``mss``.
    """

    monitor_id: int
    name: str
    x: int
    y: int
    width: int
    height: int

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)


class FocusDetector:
    """Resolve the focused monitor via ``hyprctl`` (best-effort, fails open).

    Args:
        runner: Injectable command runner (defaults to the shared
            :func:`lifescope.activity.default_runner`). Tests pass a fake to
            simulate ``hyprctl`` output without a real compositor.
    """

    def __init__(self, *, runner: CommandRunner | None = None) -> None:
        self._run = runner or _signature_aware_runner

    def focused_monitor(self) -> FocusedMonitor | None:
        """Return the focused output, or ``None`` if it can't be determined."""
        result = self._run(["hyprctl", "monitors", "-j"])
        if not result.ok:
            return None
        try:
            monitors = json.loads(result.stdout)
        except (ValueError, TypeError):
            return None
        if not isinstance(monitors, Sequence):
            return None
        for mon in monitors:
            if isinstance(mon, dict) and mon.get("focused") is True:
                return _parse_monitor(mon)
        return None

    def focused_output_name(self) -> str | None:
        """Just the focused output's name (e.g. ``"eDP-1"``), or ``None``."""
        focused = self.focused_monitor()
        return focused.name if focused else None


def _parse_monitor(mon: dict) -> FocusedMonitor | None:
    """Build a :class:`FocusedMonitor` from one ``hyprctl`` monitor object."""
    name = mon.get("name")
    if not isinstance(name, str) or not name:
        return None
    try:
        phys_w = int(mon["width"])
        phys_h = int(mon["height"])
        scale = float(mon.get("scale", 1.0)) or 1.0
        x = int(mon.get("x", 0))
        y = int(mon.get("y", 0))
        monitor_id = int(mon.get("id", 0))
    except (KeyError, TypeError, ValueError):
        return None
    # Hyprland reports physical pixels; mss works in logical coordinates.
    logical_w = int(round(phys_w / scale))
    logical_h = int(round(phys_h / scale))
    return FocusedMonitor(
        monitor_id=monitor_id, name=name, x=x, y=y, width=logical_w, height=logical_h
    )
