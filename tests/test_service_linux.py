"""Tests for the systemd user-service rendering (no real systemctl calls)."""

from __future__ import annotations

from pathlib import Path

from lifescope import service_linux


def test_render_unit_contains_required_directives() -> None:
    unit = service_linux.render_unit("/opt/venv/bin/python")
    assert "[Unit]" in unit
    assert "[Service]" in unit
    assert "[Install]" in unit
    # Supervised: must restart on failure.
    assert "Restart=on-failure" in unit
    # Runs the tracker with the given interpreter.
    assert "ExecStart=/opt/venv/bin/python -m lifescope track" in unit
    # Tied to the graphical session so it has a display to capture.
    assert "graphical-session.target" in unit
    assert "WantedBy=" in unit


def test_render_unit_pins_graphical_env(monkeypatch) -> None:
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-9")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/4242")
    unit = service_linux.render_unit("/opt/venv/bin/python")
    assert 'Environment="WAYLAND_DISPLAY=wayland-9"' in unit
    assert 'Environment="XDG_RUNTIME_DIR=/run/user/4242"' in unit


def test_render_unit_does_not_pin_hyprland_signature(monkeypatch) -> None:
    # The signature is volatile (changes each login); pinning it would go stale
    # and break hyprctl/grim. It must be resolved at runtime, never pinned.
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "sig_that_will_go_stale")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    unit = service_linux.render_unit("/opt/venv/bin/python")
    assert "HYPRLAND_INSTANCE_SIGNATURE" not in unit
    assert 'Environment="WAYLAND_DISPLAY=wayland-1"' in unit  # stable vars still pinned


def test_render_unit_omits_absent_env(monkeypatch) -> None:
    for var in service_linux._GRAPHICAL_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    unit = service_linux.render_unit("/opt/venv/bin/python")
    assert "Environment=" not in unit


def test_unit_path_respects_xdg_config_home(monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", "/tmp/cfg")
    assert service_linux.unit_path() == Path("/tmp/cfg/systemd/user/lifescope.service")


def test_unit_path_defaults_to_home_config(monkeypatch) -> None:
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", "/home/tester")
    path = service_linux.unit_path()
    assert path == Path("/home/tester/.config/systemd/user/lifescope.service")


def test_systemd_unavailable_when_systemctl_missing(monkeypatch) -> None:
    monkeypatch.setattr(service_linux.shutil, "which", lambda _name: None)
    assert service_linux.systemd_available() is False


def test_install_service_raises_without_systemd(monkeypatch) -> None:
    monkeypatch.setattr(service_linux, "systemd_available", lambda: False)
    import pytest

    with pytest.raises(RuntimeError):
        service_linux.install_service("/opt/venv/bin/python")
