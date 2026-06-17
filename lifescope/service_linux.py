"""systemd **user** service management for the LifeScope tracker (Linux).

Why a *user* service and not a system one: the tracker screenshots the active
graphical session, so it must run inside that session with access to
``$DISPLAY`` / ``$WAYLAND_DISPLAY``. A ``systemctl --user`` unit wired to
``graphical-session.target`` is exactly that — it starts when you log in and
stops when you log out, and never runs on a headless boot where there is nothing
to capture.

What this buys over the old ``.desktop`` autostart entry:

* **Supervision** — ``Restart=on-failure`` brings the daemon back if it crashes.
* **Survives suspend natively** — on system sleep the process is frozen and
  resumes on wake; combined with the :class:`~lifescope.activity.ActivityGate`
  (which pauses capture while monitors are in DPMS power-save and resumes when
  they wake), the daemon does the right thing across both monitor-blank and
  full-suspend without any extra wiring.
* **Introspectable** — ``systemctl --user status lifescope`` and
  ``journalctl --user -u lifescope`` just work.

The graphical environment variables needed for screen capture are captured at
install time and written into the unit, so the service can reach the display
regardless of how the user manager's environment was seeded.

Everything here is best-effort and degrades gracefully: if ``systemctl`` is
absent or refuses, callers can fall back to the XDG ``.desktop`` autostart entry.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from lifescope.logging_setup import get_logger

log = get_logger("service")

SERVICE_NAME = "lifescope.service"

# Graphical-session vars the capture path needs; captured from the install-time
# environment and pinned into the unit so the service can reach the display.
# NOTE: HYPRLAND_INSTANCE_SIGNATURE is deliberately NOT pinned here — it changes
# every login, so a pinned value goes stale and breaks hyprctl/grim. It is
# resolved live at runtime instead (see lifescope.wayland_env.capture_environ).
_GRAPHICAL_ENV_VARS = (
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "XAUTHORITY",
    "XDG_RUNTIME_DIR",
    "XDG_SESSION_TYPE",
    "DBUS_SESSION_BUS_ADDRESS",
)


def systemd_available() -> bool:
    """True if a usable ``systemctl --user`` is present on this machine."""
    if sys.platform != "linux" or shutil.which("systemctl") is None:
        return False
    try:
        proc = subprocess.run(
            ["systemctl", "--user", "is-system-running"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    # Any answer (running/degraded/starting) means a user manager responded.
    # "offline"/"Failed to connect" means no usable user bus (e.g. CI, headless).
    out = (proc.stdout + proc.stderr).lower()
    return "failed to connect" not in out and "offline" not in out


def unit_path() -> Path:
    """Path to the per-user systemd unit file."""
    config_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config_home) / "systemd" / "user" / SERVICE_NAME


def render_unit(python_exe: str, module: str = "lifescope") -> str:
    """Render the ``lifescope.service`` unit text.

    Args:
        python_exe: Interpreter to run the tracker with (the project venv).
        module: Module exposing the ``track`` command.
    """
    env_lines = _environment_lines()
    exec_start = f"{python_exe} -m {module} track"
    return (
        "[Unit]\n"
        "Description=LifeScope productivity tracker\n"
        "Documentation=https://github.com/lifescope\n"
        "After=graphical-session.target\n"
        "PartOf=graphical-session.target\n"
        "\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart={exec_start}\n"
        "Restart=on-failure\n"
        "RestartSec=10\n"
        # Don't fight systemd if the daemon exits cleanly on logout.
        "SuccessExitStatus=0 143\n"
        f"{env_lines}"
        "\n"
        "[Install]\n"
        "WantedBy=graphical-session.target default.target\n"
    )


def _environment_lines() -> str:
    """``Environment=`` lines for the graphical vars present at install time."""
    lines = []
    for name in _GRAPHICAL_ENV_VARS:
        value = os.environ.get(name)
        if value:
            # systemd needs values with spaces quoted; our vars rarely have them,
            # but quote defensively. Newlines are impossible in these vars.
            lines.append(f'Environment="{name}={value}"\n')
    return "".join(lines)


def _systemctl(*args: str) -> tuple[bool, str]:
    """Run ``systemctl --user <args>``; return (ok, combined output)."""
    try:
        proc = subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover - env dep
        return False, str(exc)
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


def install_service(python_exe: str | None = None, *, start: bool = True) -> Path:
    """Write, enable, and (optionally) start the systemd user service.

    Returns the unit path. Raises :class:`RuntimeError` if ``systemctl`` is not
    usable so the caller can fall back to the ``.desktop`` autostart entry.
    """
    if not systemd_available():
        raise RuntimeError("systemctl --user is not available on this system")

    python_exe = python_exe or sys.executable
    path = unit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_unit(python_exe), encoding="utf-8")

    _systemctl("daemon-reload")
    ok_enable, out_enable = _systemctl("enable", SERVICE_NAME)
    if not ok_enable:
        log.warning("systemctl enable returned: %s", out_enable)

    if start:
        # Restart (not just start) so re-running setup picks up unit changes.
        ok_start, out_start = _systemctl("restart", SERVICE_NAME)
        if not ok_start:
            log.warning("systemctl restart returned: %s", out_start)

    return path


def uninstall_service() -> bool:
    """Stop, disable, and remove the systemd user service. True if one existed."""
    existed = unit_path().exists()
    if systemd_available():
        _systemctl("stop", SERVICE_NAME)
        _systemctl("disable", SERVICE_NAME)
    if existed:
        try:
            unit_path().unlink()
        except OSError as exc:  # pragma: no cover - disk failure path
            log.warning("could not remove unit file: %s", exc)
    if systemd_available():
        _systemctl("daemon-reload")
    return existed
