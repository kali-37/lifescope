"""Screen-state detection — the gate that pauses capture when nobody is there.

The tracker should only spend API quota (and disk) on screenshots when there is
actually something to see. This module answers one question — *what is the screen
doing right now?* — and the tracker uses the answer to skip capture cycles while
the display is asleep or the session is locked, then resume the moment it wakes.

The detection is deliberately layered and best-effort. It consults, in order:

1. **logind** (``loginctl show-session``) for the cross-desktop ``LockedHint`` /
   ``Active`` flags. This is the portable signal and works under X11, Wayland,
   GNOME, KDE, sway, Hyprland — anything backed by systemd-logind.
2. **Hyprland** (``hyprctl monitors -j``) for true per-monitor DPMS power state,
   since Wayland has no ``xset``/DPMS query.
3. **X11** (``xset q``) DPMS state when running under Xorg.

Any probe that is missing, errors, or times out is simply skipped. If *every*
probe is unavailable the gate reports :data:`ScreenState.ACTIVE` — i.e. it fails
*open*, never silently pausing a correctly-running daemon.

The single public entry point is :meth:`ActivityGate.current_state`. Subprocess
invocation is injected (``runner``) so the logic is unit-testable without a real
display.
"""

from __future__ import annotations

import enum
import json
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lifescope.logging_setup import get_logger

log = get_logger("activity")

# A probe returns (stdout, ok). ``ok`` is False when the command is missing,
# non-zero, or times out — the caller then falls through to the next probe.
CommandRunner = Callable[[Sequence[str]], "ProbeResult"]

_PROBE_TIMEOUT_SECONDS = 3.0


class ScreenState(enum.Enum):
    """What the screen is doing, ordered from "capture" to "skip"."""

    ACTIVE = "active"
    """A display is powered on and the session is unlocked — capture normally."""

    IDLE = "idle"
    """Session marked idle by logind but still powered/unlocked — still captured."""

    LOCKED = "locked"
    """The session is locked (lock screen up) — skip capture."""

    DISPLAY_OFF = "display_off"
    """Every monitor is in DPMS power-save (monitor sleep) — skip capture."""

    @property
    def should_capture(self) -> bool:
        """Whether the tracker should take a screenshot in this state."""
        return self in (ScreenState.ACTIVE, ScreenState.IDLE)


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """The outcome of running one detection command."""

    stdout: str
    ok: bool

    @classmethod
    def failed(cls) -> ProbeResult:
        return cls(stdout="", ok=False)


def default_runner(
    cmd: Sequence[str], *, env: dict[str, str] | None = None
) -> ProbeResult:
    """Run ``cmd`` with a short timeout; never raise.

    Shared by every module that probes the system through a CLI tool
    (:class:`ActivityGate` here, :class:`~lifescope.focus.FocusDetector` for the
    focused-monitor lookup). It fails *open*: a missing tool, non-zero exit, or
    timeout yields ``ok=False`` rather than an exception, so callers can fall
    through to the next probe or a sensible default.

    Args:
        cmd: Command and arguments.
        env: Optional environment override (e.g. with a corrected Hyprland
            signature). ``None`` inherits the current process environment.
    """
    if shutil.which(cmd[0]) is None:
        return ProbeResult.failed()
    try:
        proc = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=_PROBE_TIMEOUT_SECONDS,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover - env dep
        log.debug("probe %s failed: %s", cmd[0], exc)
        return ProbeResult.failed()
    if proc.returncode != 0:
        return ProbeResult(stdout=proc.stdout, ok=False)
    return ProbeResult(stdout=proc.stdout, ok=True)


# Backwards-compatible private alias (kept so existing references keep working).
_default_runner = default_runner


class ActivityGate:
    """Resolve the current :class:`ScreenState` from available system probes.

    Args:
        session_id: logind session id to query. ``"self"`` (the default) resolves
            to the caller's own session, which is correct for a per-user daemon.
        runner: Injectable command runner (defaults to a real subprocess runner).
            Tests pass a fake to simulate locked / display-off conditions.
        enable_hyprland: Consult ``hyprctl`` for per-monitor DPMS. Auto-detected
            from ``$HYPRLAND_INSTANCE_SIGNATURE`` when left ``None``.
    """

    def __init__(
        self,
        *,
        session_id: str = "self",
        runner: CommandRunner | None = None,
        enable_hyprland: bool | None = None,
    ) -> None:
        self._session_id = session_id
        self._run = runner or default_runner
        if enable_hyprland is None:
            import os

            enable_hyprland = bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"))
        self._enable_hyprland = enable_hyprland

    # ── Public API ────────────────────────────────────────────────────────────
    def current_state(self) -> ScreenState:
        """Return the screen's current state (best-effort, fails open to ACTIVE)."""
        logind = self._query_logind()

        # A lock screen is authoritative regardless of power state.
        if logind.get("locked") is True:
            return ScreenState.LOCKED

        # Monitor power-save: skip only when we positively know all displays off.
        if self._all_displays_off():
            return ScreenState.DISPLAY_OFF

        if logind.get("idle") is True:
            return ScreenState.IDLE

        return ScreenState.ACTIVE

    # ── logind ────────────────────────────────────────────────────────────────
    def _query_logind(self) -> dict[str, bool | None]:
        """Parse ``LockedHint`` / ``IdleHint`` from ``loginctl show-session``."""
        result = self._run(
            [
                "loginctl",
                "show-session",
                self._session_id,
                "-p",
                "LockedHint",
                "-p",
                "IdleHint",
                "-p",
                "Active",
            ]
        )
        if not result.ok:
            return {"locked": None, "idle": None, "active": None}
        fields = _parse_kv(result.stdout)
        return {
            "locked": _as_bool(fields.get("LockedHint")),
            "idle": _as_bool(fields.get("IdleHint")),
            "active": _as_bool(fields.get("Active")),
        }

    # ── Display power ─────────────────────────────────────────────────────────
    def _all_displays_off(self) -> bool:
        """True only if a probe *positively* reports every display powered off."""
        if self._enable_hyprland:
            off = self._hyprland_all_off()
            if off is not None:
                return off
        return self._xset_dpms_off() or False

    def _hyprland_all_off(self) -> bool | None:
        """Per-monitor DPMS via ``hyprctl monitors -j``.

        Returns True if every enabled monitor has ``dpmsStatus == False``, False
        if any is on, and ``None`` if the probe is unavailable/unparseable.
        """
        result = self._run(["hyprctl", "monitors", "-j"])
        if not result.ok:
            return None
        try:
            monitors = json.loads(result.stdout)
        except (ValueError, TypeError):
            return None
        enabled = [m for m in monitors if not m.get("disabled", False)]
        if not enabled:
            return None
        return all(m.get("dpmsStatus") is False for m in enabled)

    def _xset_dpms_off(self) -> bool | None:
        """X11 DPMS state via ``xset q``. ``None`` when unavailable."""
        result = self._run(["xset", "q"])
        if not result.ok:
            return None
        text = result.stdout.lower()
        if "dpms is enabled" not in text and "monitor is" not in text:
            return None
        # xset prints "Monitor is On" / "Off" / "Standby" / "Suspend".
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("monitor is"):
                return line.endswith(("off", "standby", "suspend"))
        return None


# ── Parsing helpers ───────────────────────────────────────────────────────────
def _parse_kv(text: str) -> dict[str, str]:
    """Parse ``key=value`` lines (the ``loginctl -p`` output format)."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip()] = value.strip()
    return out


def _as_bool(value: str | None) -> bool | None:
    """Coerce a logind ``yes``/``no`` string to a bool (``None`` if unknown)."""
    if value is None:
        return None
    low = value.strip().lower()
    if low in {"yes", "true", "1"}:
        return True
    if low in {"no", "false", "0"}:
        return False
    return None
