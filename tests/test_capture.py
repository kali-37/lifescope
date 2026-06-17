"""Tests for screenshot capture — focused-monitor selection and fallbacks.

No real compositor or display is touched: the focus detector and the output
grabber are injected, and the ``mss`` fallback path is exercised with a fake
``mss`` context manager.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from lifescope.capture import MonitorCapturer, _match_focused_index
from lifescope.config import Settings
from lifescope.focus import FocusedMonitor


# ── Fakes ─────────────────────────────────────────────────────────────────────
class StubFocus:
    """Returns a scripted focused monitor (or None)."""

    def __init__(self, focused: FocusedMonitor | None) -> None:
        self._focused = focused

    def focused_monitor(self) -> FocusedMonitor | None:
        return self._focused


def _png_bytes(width: int, height: int, color: tuple[int, int, int] = (10, 20, 30)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


class _FakeGrab:
    """A PIL-backed grim stand-in; records the output names it was asked for."""

    def __init__(self, png: bytes | None) -> None:
        self._png = png
        self.names: list[str | None] = []

    def __call__(self, name: str | None = None) -> bytes | None:
        self.names.append(name)
        return self._png


class _FakeShot:
    """Mimics an mss grab result (size + bgra buffer).

    Produces a non-uniform (gradient) buffer so frames aren't flagged blank by the
    black-frame guard; pass ``blank=True`` to simulate the Wayland all-black case.
    """

    def __init__(self, width: int, height: int, *, blank: bool = False) -> None:
        self.size = (width, height)
        if blank:
            self.bgra = bytes([0, 0, 0, 255]) * (width * height)
        else:
            # Varying per-pixel values → real luma variance, not "blank".
            px = bytearray()
            for i in range(width * height):
                v = (i * 7) % 256
                px += bytes([v, v, v, 255])
            self.bgra = bytes(px)


class _FakeSct:
    def __init__(self, monitors: list[dict], *, blank: bool = False) -> None:
        # mss.monitors[0] is the virtual bbox; index 1.. are physical.
        self.monitors = [{"left": 0, "top": 0, "width": 9999, "height": 9999}, *monitors]
        self._blank = blank

    def grab(self, monitor: dict) -> _FakeShot:
        return _FakeShot(monitor["width"], monitor["height"], blank=self._blank)

    def __enter__(self) -> _FakeSct:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    import os

    os.environ["OPENROUTER_KEYS"] = "sk-or-test|t"
    os.environ["DATA_DIR"] = str(tmp_path)
    s = Settings.from_env()
    # Don't write screenshots to disk during capture tests.
    return dataclasses.replace(s, save_screenshots=False)


# ── grim (preferred) path ─────────────────────────────────────────────────────
def test_capture_active_uses_grim_for_focused_output(settings: Settings) -> None:
    focused = FocusedMonitor(monitor_id=2, name="eDP-1", x=0, y=0, width=1440, height=900)
    grab = _FakeGrab(_png_bytes(1440, 900))
    cap = MonitorCapturer(settings, focus_detector=StubFocus(focused), output_grabber=grab)

    frames = cap.capture_active(when=datetime(2026, 6, 16, 10, 0, 0))

    assert len(frames) == 1
    assert grab.names == ["eDP-1"]  # grabbed by name, no geometry mapping
    assert frames[0].monitor_index == 2  # carries the Hyprland monitor id


def test_capture_active_downscales_wide_frame(settings: Settings) -> None:
    focused = FocusedMonitor(monitor_id=0, name="DP-3", x=0, y=0, width=2560, height=1440)
    grab = _FakeGrab(_png_bytes(2560, 1440))
    cap = MonitorCapturer(settings, focus_detector=StubFocus(focused), output_grabber=grab)

    frame = cap.capture_active()[0]

    assert frame.width == settings.max_image_width  # resized down to the cap
    assert frame.image_b64  # produced a JPEG payload


# ── mss fallback paths ────────────────────────────────────────────────────────
def test_falls_back_to_mss_when_grim_unavailable(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    focused = FocusedMonitor(monitor_id=1, name="DP-3", x=0, y=0, width=1600, height=900)
    grab = _FakeGrab(None)  # grim returns nothing → fall through to mss
    fake = _FakeSct([{"width": 1440, "height": 900}, {"width": 1600, "height": 900}])
    monkeypatch.setattr("lifescope.capture.mss.mss", lambda: fake)

    cap = MonitorCapturer(settings, focus_detector=StubFocus(focused), output_grabber=grab)
    frames = cap.capture_active()

    assert len(frames) == 1
    # focused output is 1600×900 → matches mss monitor index 1 → id carried through
    assert frames[0].monitor_index == 1
    assert frames[0].width == 1280  # 1600 downscaled to max_image_width


def test_falls_back_to_primary_when_no_focus(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    grab = _FakeGrab(None)
    fake = _FakeSct([{"width": 1366, "height": 768}])
    monkeypatch.setattr("lifescope.capture.mss.mss", lambda: fake)

    cap = MonitorCapturer(settings, focus_detector=StubFocus(None), output_grabber=grab)
    frames = cap.capture_active()

    assert len(frames) == 1
    assert frames[0].monitor_index == 0  # primary monitor index when focus unknown


# ── grim whole-layout fallback (focus unknown, but Wayland present) ───────────
def test_grim_whole_layout_when_focus_unknown(settings: Settings) -> None:
    # No focus info (stale hyprctl) but grim still works → shoot the whole layout
    # rather than dropping to a black mss capture.
    grab = _FakeGrab(_png_bytes(1920, 1080))
    cap = MonitorCapturer(settings, focus_detector=StubFocus(None), output_grabber=grab)

    frames = cap.capture_active()

    assert len(frames) == 1
    assert grab.names == [None]  # whole-layout grab (no -o)
    assert frames[0].monitor_index == 0


# ── blank-frame rejection (the anti-hallucination guard) ──────────────────────
def test_blank_grim_frame_is_discarded(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    focused = FocusedMonitor(monitor_id=1, name="DP-3", x=0, y=0, width=1440, height=900)
    grab = _FakeGrab(_png_bytes(1440, 900, color=(0, 0, 0)))  # pure black
    # Pin the final mss resort to black too, so the test is host-independent.
    fake = _FakeSct([{"width": 1440, "height": 900}], blank=True)
    monkeypatch.setattr("lifescope.capture.mss.mss", lambda: fake)
    cap = MonitorCapturer(settings, focus_detector=StubFocus(focused), output_grabber=grab)

    # Black by-name grab, black whole-layout grab, black mss → nothing usable.
    assert cap.capture_active() == []


def test_blank_mss_frame_is_discarded(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    grab = _FakeGrab(None)  # no grim → mss path
    fake = _FakeSct([{"width": 1440, "height": 900}], blank=True)  # all-black mss
    monkeypatch.setattr("lifescope.capture.mss.mss", lambda: fake)

    cap = MonitorCapturer(settings, focus_detector=StubFocus(None), output_grabber=grab)

    assert cap.capture_active() == []  # Wayland black frame refused, not analysed


def test_nonblank_mss_frame_is_kept(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    grab = _FakeGrab(None)
    fake = _FakeSct([{"width": 1440, "height": 900}], blank=False)
    monkeypatch.setattr("lifescope.capture.mss.mss", lambda: fake)

    cap = MonitorCapturer(settings, focus_detector=StubFocus(None), output_grabber=grab)

    assert len(cap.capture_active()) == 1  # real (varied) frame survives the guard


# ── screen-diff idle detection (per-monitor) ──────────────────────────────────
class _SeqGrab:
    """A grim stand-in that returns successive PNGs from a list (last repeats)."""

    def __init__(self, pngs: list[bytes]) -> None:
        self._pngs = pngs
        self.calls = 0

    def __call__(self, name: str | None = None) -> bytes | None:
        png = self._pngs[min(self.calls, len(self._pngs) - 1)]
        self.calls += 1
        return png


def test_first_capture_has_no_change_fraction(settings: Settings) -> None:
    focused = FocusedMonitor(monitor_id=0, name="eDP-1", x=0, y=0, width=200, height=150)
    grab = _SeqGrab([_png_bytes(200, 150, color=(40, 80, 120))])
    cap = MonitorCapturer(settings, focus_detector=StubFocus(focused), output_grabber=grab)

    frame = cap.capture_active()[0]
    # No baseline yet → unknown change → must be analysed (not idle).
    assert frame.changed_fraction is None


def test_identical_successive_frames_report_zero_change(settings: Settings) -> None:
    focused = FocusedMonitor(monitor_id=0, name="eDP-1", x=0, y=0, width=200, height=150)
    png = _png_bytes(200, 150, color=(40, 80, 120))
    grab = _SeqGrab([png, png])  # same image twice
    cap = MonitorCapturer(settings, focus_detector=StubFocus(focused), output_grabber=grab)

    first = cap.capture_active()[0]
    second = cap.capture_active()[0]
    assert first.changed_fraction is None
    assert second.changed_fraction == 0.0  # static screen → idle candidate


def test_changed_frame_reports_high_change(settings: Settings) -> None:
    focused = FocusedMonitor(monitor_id=0, name="eDP-1", x=0, y=0, width=200, height=150)
    # Use non-black colors so neither frame trips the blank-frame guard; the large
    # luma jump between them is what should register as a high change fraction.
    grab = _SeqGrab(
        [_png_bytes(200, 150, color=(30, 30, 30)), _png_bytes(200, 150, color=(240, 240, 240))]
    )
    cap = MonitorCapturer(settings, focus_detector=StubFocus(focused), output_grabber=grab)

    cap.capture_active()  # dark baseline
    second = cap.capture_active()[0]  # now bright
    assert second.changed_fraction == 1.0


def test_encode_tracks_signatures_per_monitor_independently(settings: Settings) -> None:
    # Drive _encode directly to prove each monitor_index keeps its own baseline.
    cap = MonitorCapturer(settings, focus_detector=StubFocus(None), output_grabber=_FakeGrab(None))
    when = datetime(2026, 6, 16, 10, 0, 0)
    img_a = Image.new("RGB", (200, 150), (30, 60, 90))
    img_b = Image.new("RGB", (200, 150), (200, 200, 200))

    assert cap._encode(img_a, 0, when).changed_fraction is None  # monitor 0 first
    assert cap._encode(img_b, 1, when).changed_fraction is None  # monitor 1 first (independent)
    assert cap._encode(img_a, 0, when).changed_fraction == 0.0  # monitor 0 unchanged
    assert cap._encode(img_b, 1, when).changed_fraction == 0.0  # monitor 1 unchanged
    # Changing monitor 0 must not have been influenced by monitor 1's frames.
    assert cap._encode(img_b, 0, when).changed_fraction == 1.0


# ── geometry matcher ──────────────────────────────────────────────────────────
def test_match_focused_index_by_resolution() -> None:
    monitors = [{"width": 1440, "height": 900}, {"width": 1600, "height": 900}]
    focused = FocusedMonitor(monitor_id=9, name="X", x=0, y=0, width=1600, height=900)
    assert _match_focused_index(focused, monitors) == 1


def test_match_focused_index_defaults_to_primary_on_no_match() -> None:
    monitors = [{"width": 1440, "height": 900}]
    focused = FocusedMonitor(monitor_id=9, name="X", x=0, y=0, width=3840, height=2160)
    assert _match_focused_index(focused, monitors) == 0


def test_match_focused_index_none_focus_is_primary() -> None:
    monitors = [{"width": 1440, "height": 900}, {"width": 1600, "height": 900}]
    assert _match_focused_index(None, monitors) == 0
