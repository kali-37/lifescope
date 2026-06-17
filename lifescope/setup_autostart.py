"""First-run bootstrap and cross-platform autostart installer for LifeScope.

This module is the one-time installer described in the product spec. It does two
independent things, each usable on its own:

* :func:`bootstrap` — prepare the local environment: create the data directory
  tree, create/migrate the SQLite database, and seed a ``.env`` from the example
  if one is missing.
* :func:`install_autostart` / :func:`uninstall_autostart` — register (or remove)
  a per-user autostart entry so ``<python> -m lifescope track`` launches on login.
  The mechanism is chosen by :data:`sys.platform`:

  =========  ===============================================================
  Platform   Mechanism
  =========  ===============================================================
  ``linux``  systemd **user** service ``lifescope.service`` (supervised, with
             ``Restart=on-failure``); falls back to an XDG ``.desktop`` autostart
             entry when ``systemctl --user`` is unavailable.
  ``darwin`` ``~/Library/LaunchAgents/com.lifescope.tracker.plist`` + launchctl
  ``win32``  ``HKCU\\...\\CurrentVersion\\Run`` value ``LifeScope`` via winreg
  =========  ===============================================================

On Linux the systemd unit starts at login and is supervised across crashes;
system suspend is handled natively (the process freezes and resumes on wake),
while *monitor* sleep is handled by the :class:`~lifescope.activity.ActivityGate`
inside the running daemon. The two together mean capture pauses whenever the
screen is off or locked and resumes the instant it wakes — no polling cron, no
manual restart.

The :data:`setup` Click command wires these together for the CLI.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import click
from rich.console import Console

from lifescope.config import ROOT_DIR, Settings

# ── Constants (no magic strings scattered across the module) ──────────────────
_TRACK_MODULE = "lifescope"
"""Default module run by the autostart entry (``python -m <module> track``)."""

_DESKTOP_FILE_NAME = "lifescope.desktop"
_LAUNCH_AGENT_LABEL = "com.lifescope.tracker"
_WINDOWS_RUN_VALUE = "LifeScope"
_WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

_MACOS_STDOUT_LOG = "/tmp/lifescope.log"
_MACOS_STDERR_LOG = "/tmp/lifescope_error.log"

_ENV_FILE = ROOT_DIR / ".env"
_ENV_EXAMPLE_FILE = ROOT_DIR / ".env.example"

_console = Console()


# ── Path helpers ──────────────────────────────────────────────────────────────
def _linux_autostart_path() -> Path:
    """Return the XDG autostart ``.desktop`` path for the current user."""
    return Path.home() / ".config" / "autostart" / _DESKTOP_FILE_NAME


def _macos_launch_agent_path() -> Path:
    """Return the LaunchAgent plist path for the current user."""
    return Path.home() / "Library" / "LaunchAgents" / f"{_LAUNCH_AGENT_LABEL}.plist"


# ── Content builders ──────────────────────────────────────────────────────────
def _desktop_entry(python_exe: str, module: str) -> str:
    """Render a freedesktop.org Desktop Entry that runs the tracker daemon."""
    exec_cmd = f"{python_exe} -m {module} track"
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=LifeScope Tracker\n"
        f"Exec={exec_cmd}\n"
        "Hidden=false\n"
        "NoDisplay=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def _launch_agent_plist(python_exe: str, module: str) -> str:
    """Render a macOS LaunchAgent plist for the tracker daemon."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "    <key>Label</key>\n"
        f"    <string>{_LAUNCH_AGENT_LABEL}</string>\n"
        "    <key>ProgramArguments</key>\n"
        "    <array>\n"
        f"        <string>{python_exe}</string>\n"
        "        <string>-m</string>\n"
        f"        <string>{module}</string>\n"
        "        <string>track</string>\n"
        "    </array>\n"
        "    <key>RunAtLoad</key>\n"
        "    <true/>\n"
        "    <key>KeepAlive</key>\n"
        "    <true/>\n"
        "    <key>StandardOutPath</key>\n"
        f"    <string>{_MACOS_STDOUT_LOG}</string>\n"
        "    <key>StandardErrorPath</key>\n"
        f"    <string>{_MACOS_STDERR_LOG}</string>\n"
        "</dict>\n"
        "</plist>\n"
    )


# ── Platform install/uninstall implementations ────────────────────────────────
def _install_linux(python_exe: str, module: str) -> tuple[str, Path]:
    """Install Linux autostart, preferring a supervised systemd user service.

    Returns ``(mechanism, path)`` where mechanism is ``"systemd"`` or
    ``"desktop"`` so the caller can report which one was used.
    """
    from lifescope import service_linux  # noqa: PLC0415 - keep import local/cheap

    if service_linux.systemd_available():
        try:
            path = service_linux.install_service(python_exe, start=True)
            # A leftover .desktop entry would double-start the daemon; drop it.
            _uninstall_linux_desktop()
            return "systemd", path
        except (RuntimeError, OSError) as exc:
            _console.print(
                f"[yellow]systemd service install failed ({exc}); "
                "falling back to .desktop autostart.[/]"
            )

    target = _linux_autostart_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_desktop_entry(python_exe, module), encoding="utf-8")
    return "desktop", target


def _install_macos(python_exe: str, module: str) -> Path:
    """Write the LaunchAgent plist, try ``launchctl load``, return its path."""
    target = _macos_launch_agent_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_launch_agent_plist(python_exe, module), encoding="utf-8")
    _try_launchctl("load", target)
    return target


def _install_windows(python_exe: str, module: str) -> str:
    """Set the HKCU Run registry value and return the command string."""
    import winreg  # noqa: PLC0415 — guarded import; only present on Windows

    command = f'"{python_exe}" -m {module} track'
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, _WINDOWS_RUN_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, _WINDOWS_RUN_VALUE, 0, winreg.REG_SZ, command)
    return command


def _uninstall_linux_desktop() -> bool:
    """Remove the autostart ``.desktop`` file. Return True if one existed."""
    target = _linux_autostart_path()
    if target.exists():
        target.unlink()
        return True
    return False


def _uninstall_linux() -> bool:
    """Remove both the systemd user service and any ``.desktop`` entry."""
    from lifescope import service_linux  # noqa: PLC0415

    removed_service = service_linux.uninstall_service()
    removed_desktop = _uninstall_linux_desktop()
    return removed_service or removed_desktop


def _uninstall_macos() -> bool:
    """Unload + remove the LaunchAgent plist. Return True if one existed."""
    target = _macos_launch_agent_path()
    if target.exists():
        _try_launchctl("unload", target)
        target.unlink()
        return True
    return False


def _uninstall_windows() -> bool:
    """Delete the HKCU Run value. Return True if it existed."""
    import winreg  # noqa: PLC0415 — guarded import; only present on Windows

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _WINDOWS_RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, _WINDOWS_RUN_VALUE)
        return True
    except FileNotFoundError:
        # Either the Run key or the LifeScope value is absent — nothing to do.
        return False


def _try_launchctl(action: str, plist_path: Path) -> None:
    """Best-effort ``launchctl load/unload``; never raise if it is unavailable."""
    try:
        subprocess.run(
            ["launchctl", action, str(plist_path)],
            check=False,
            capture_output=True,
        )
    except (FileNotFoundError, OSError) as exc:  # launchctl missing / not runnable
        _console.print(f"[yellow]launchctl {action} skipped:[/] {exc}")


# ── Public autostart API ──────────────────────────────────────────────────────
def install_autostart(python_exe: str | None = None, module: str = _TRACK_MODULE) -> None:
    """Install a per-user autostart entry that runs ``python -m <module> track``.

    Args:
        python_exe: Interpreter to launch the tracker with. Defaults to the
            currently running interpreter (:data:`sys.executable`), which is the
            project's virtualenv when invoked through the LifeScope CLI.
        module: Importable module exposing the ``track`` command. Defaults to
            ``"lifescope"``.

    Unsupported platforms are reported but do not raise.
    """
    python_exe = python_exe or sys.executable

    if sys.platform.startswith("linux"):
        mechanism, path = _install_linux(python_exe, module)
        if mechanism == "systemd":
            _console.print(f"[green]systemd user service installed & started[/] -> {path}")
            _console.print(
                "  [dim]manage with:[/] systemctl --user status lifescope · "
                "journalctl --user -u lifescope -f"
            )
        else:
            _console.print(f"[green]Autostart installed[/] -> {path}")
    elif sys.platform == "darwin":
        path = _install_macos(python_exe, module)
        _console.print(f"[green]LaunchAgent installed[/] -> {path}")
    elif sys.platform == "win32":
        command = _install_windows(python_exe, module)
        _console.print(
            f"[green]Registry Run key set[/] HKCU\\...\\Run\\"
            f"{_WINDOWS_RUN_VALUE} = {command}"
        )
    else:  # pragma: no cover — exotic platform
        _console.print(
            f"[yellow]Autostart not supported on platform '{sys.platform}'; "
            "skipping.[/]"
        )


def uninstall_autostart() -> None:
    """Remove any per-user autostart entry installed by :func:`install_autostart`."""
    if sys.platform.startswith("linux"):
        removed = _uninstall_linux()
    elif sys.platform == "darwin":
        removed = _uninstall_macos()
    elif sys.platform == "win32":
        removed = _uninstall_windows()
    else:  # pragma: no cover — exotic platform
        _console.print(
            f"[yellow]Autostart not supported on platform '{sys.platform}'.[/]"
        )
        return

    if removed:
        _console.print("[green]Autostart entry removed.[/]")
    else:
        _console.print("[dim]No autostart entry was present.[/]")


# ── Bootstrap ─────────────────────────────────────────────────────────────────
def _seed_env_file() -> bool:
    """Copy ``.env.example`` -> ``.env`` if missing. Return True if seeded."""
    if _ENV_FILE.exists():
        return False
    if not _ENV_EXAMPLE_FILE.exists():
        _console.print(
            f"[yellow].env is missing and no template found at "
            f"{_ENV_EXAMPLE_FILE}; skipping.[/]"
        )
        return False
    shutil.copyfile(_ENV_EXAMPLE_FILE, _ENV_FILE)
    return True


def bootstrap() -> None:
    """Prepare the local environment for a first run.

    Ensures the data/screenshot directories exist, creates and migrates the
    SQLite database, and seeds ``.env`` from ``.env.example`` when absent. A rich
    summary of what happened is printed at the end.
    """
    # Import here so the module imports cleanly even if app wiring is heavy.
    from lifescope.app import build_database  # noqa: PLC0415

    settings = Settings.from_env()
    settings.ensure_dirs()

    database = build_database(settings)
    database.close()

    env_seeded = _seed_env_file()

    _console.print("[bold green]LifeScope bootstrap complete[/]")
    _console.print(f"  data dir   : {settings.data_dir}")
    _console.print(f"  screenshots: {settings.screenshot_dir}")
    _console.print(f"  database   : {settings.db_path}")
    if env_seeded:
        _console.print(
            f"  [yellow].env created from .env.example -> add your OpenRouter "
            f"key(s) in {_ENV_FILE}[/]"
        )
    else:
        _console.print(f"  .env       : {_ENV_FILE} (already present)")


# ── Click command ─────────────────────────────────────────────────────────────
@click.command(name="setup")
@click.option(
    "--no-autostart",
    is_flag=True,
    default=False,
    help="Run first-run bootstrap but do not install the autostart entry.",
)
@click.option(
    "--uninstall",
    is_flag=True,
    default=False,
    help="Remove the autostart entry and exit (no bootstrap).",
)
def setup(no_autostart: bool, uninstall: bool) -> None:
    """One-time installer: prepare data/DB and register login autostart."""
    if uninstall:
        uninstall_autostart()
        return

    bootstrap()
    if no_autostart:
        _console.print("[dim]Autostart installation skipped (--no-autostart).[/]")
        return
    install_autostart()


if __name__ == "__main__":  # pragma: no cover
    setup()
