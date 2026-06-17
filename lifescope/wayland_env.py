"""Resolve a *working* Wayland/Hyprland environment for capture subprocesses.

The systemd user unit pins ``WAYLAND_DISPLAY`` and ``HYPRLAND_INSTANCE_SIGNATURE``
at install time. ``WAYLAND_DISPLAY`` is stable across logins, but the Hyprland
*instance signature* changes every session — so a pinned value goes stale the
next time the user logs in, and ``hyprctl`` then fails with "couldn't connect".
That broke focus detection, which silently dropped the daemon back to an ``mss``
capture that returns all-black frames under Wayland (XWayland can't see Wayland
surfaces) — which the vision model then *hallucinated* activity onto.

This module discovers the live signature from Hyprland's runtime socket directory
(``$XDG_RUNTIME_DIR/hypr/<signature>/``) so ``hyprctl`` and ``grim`` talk to the
session that is actually running, regardless of what the unit pinned. It is
best-effort: if nothing can be discovered the process environment is returned
unchanged.
"""

from __future__ import annotations

import os
from pathlib import Path

from lifescope.logging_setup import get_logger

log = get_logger("wayland")


def _runtime_dir(environ: dict[str, str]) -> Path | None:
    """The user's XDG runtime dir, falling back to ``/run/user/<uid>``."""
    xdg = environ.get("XDG_RUNTIME_DIR")
    if xdg:
        return Path(xdg)
    try:
        return Path(f"/run/user/{os.getuid()}")
    except AttributeError:  # pragma: no cover - non-POSIX
        return None


def live_hyprland_signature(environ: dict[str, str] | None = None) -> str | None:
    """Return the signature of the running Hyprland instance, or ``None``.

    Looks for a live ``.socket.sock`` under ``$XDG_RUNTIME_DIR/hypr/<sig>/``. When
    several instances are present (rare), the most recently modified wins.
    """
    environ = environ if environ is not None else dict(os.environ)
    runtime = _runtime_dir(environ)
    if runtime is None:
        return None
    hypr_dir = runtime / "hypr"
    if not hypr_dir.is_dir():
        return None

    candidates = []
    try:
        for entry in hypr_dir.iterdir():
            if entry.is_dir() and (entry / ".socket.sock").exists():
                candidates.append(entry)
    except OSError as exc:  # pragma: no cover - env dep
        log.debug("could not scan %s: %s", hypr_dir, exc)
        return None
    if not candidates:
        return None
    # Most-recently-touched socket dir = the current session.
    newest = max(candidates, key=lambda p: p.stat().st_mtime)
    return newest.name


def capture_environ(base: dict[str, str] | None = None) -> dict[str, str]:
    """A copy of ``base`` env with a *working* Hyprland signature patched in.

    If the pinned ``HYPRLAND_INSTANCE_SIGNATURE`` is missing or stale and a live
    instance can be discovered, the live signature replaces it. Everything else
    (notably ``WAYLAND_DISPLAY``, ``XDG_RUNTIME_DIR``) is preserved.
    """
    env = dict(base if base is not None else os.environ)
    pinned = env.get("HYPRLAND_INSTANCE_SIGNATURE")
    live = live_hyprland_signature(env)
    if live and live != pinned:
        log.debug(
            "patching Hyprland signature: pinned=%s -> live=%s",
            (pinned or "<unset>")[:16],
            live[:16],
        )
        env["HYPRLAND_INSTANCE_SIGNATURE"] = live
    return env
