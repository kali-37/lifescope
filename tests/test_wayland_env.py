"""Tests for live Hyprland signature discovery.

The systemd unit pins a signature that goes stale every login; these verify we
discover the live one from the runtime socket directory and patch it into the
capture environment.
"""

from __future__ import annotations

from pathlib import Path

from lifescope.wayland_env import capture_environ, live_hyprland_signature


def _make_instance(runtime: Path, sig: str, *, with_socket: bool = True) -> None:
    inst = runtime / "hypr" / sig
    inst.mkdir(parents=True, exist_ok=True)
    if with_socket:
        (inst / ".socket.sock").write_bytes(b"")


def test_discovers_live_signature(tmp_path: Path) -> None:
    _make_instance(tmp_path, "live_sig_123")
    env = {"XDG_RUNTIME_DIR": str(tmp_path)}
    assert live_hyprland_signature(env) == "live_sig_123"


def test_none_when_no_hypr_dir(tmp_path: Path) -> None:
    env = {"XDG_RUNTIME_DIR": str(tmp_path)}
    assert live_hyprland_signature(env) is None


def test_none_when_instance_has_no_socket(tmp_path: Path) -> None:
    _make_instance(tmp_path, "dead_sig", with_socket=False)
    env = {"XDG_RUNTIME_DIR": str(tmp_path)}
    assert live_hyprland_signature(env) is None


def test_picks_newest_when_multiple(tmp_path: Path) -> None:
    import os

    _make_instance(tmp_path, "old_sig")
    _make_instance(tmp_path, "new_sig")
    # Make new_sig clearly the most recently modified.
    old = tmp_path / "hypr" / "old_sig"
    os.utime(old, (1_000_000, 1_000_000))
    assert live_hyprland_signature({"XDG_RUNTIME_DIR": str(tmp_path)}) == "new_sig"


def test_capture_environ_patches_stale_signature(tmp_path: Path) -> None:
    _make_instance(tmp_path, "live_sig")
    base = {
        "XDG_RUNTIME_DIR": str(tmp_path),
        "HYPRLAND_INSTANCE_SIGNATURE": "stale_pinned_sig",
        "WAYLAND_DISPLAY": "wayland-1",
    }
    patched = capture_environ(base)
    assert patched["HYPRLAND_INSTANCE_SIGNATURE"] == "live_sig"
    assert patched["WAYLAND_DISPLAY"] == "wayland-1"  # untouched
    # The input dict is not mutated.
    assert base["HYPRLAND_INSTANCE_SIGNATURE"] == "stale_pinned_sig"


def test_capture_environ_keeps_env_when_nothing_to_discover(tmp_path: Path) -> None:
    base = {
        "XDG_RUNTIME_DIR": str(tmp_path),
        "HYPRLAND_INSTANCE_SIGNATURE": "pinned",
    }
    patched = capture_environ(base)
    # No live instance → leave the pinned value as-is.
    assert patched["HYPRLAND_INSTANCE_SIGNATURE"] == "pinned"
