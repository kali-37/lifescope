"""Screenshot capture — the focused monitor, or every monitor.

Two capture strategies share one encode/persist path:

* :meth:`MonitorCapturer.capture_active` grabs **only the monitor the user is
  looking at**. On Wayland/Hyprland it asks :class:`~lifescope.focus.FocusDetector`
  for the focused output and shoots it by name with ``grim`` — capturing one
  output by name sidesteps the brittle problem of mapping compositor geometry to
  ``mss``'s monitor ordering. This is the default the tracker uses, so analytics
  reflect the active screen instead of double-counting an idle second monitor.
* :meth:`MonitorCapturer.capture_all` grabs **every** physical monitor via
  ``mss``. Kept for non-Hyprland hosts and as the fallback when focus detection
  or ``grim`` is unavailable.

Both downscale wide frames with Pillow and produce a base64 JPEG ready for the
vision API, optionally persisting it to
``data/screenshots/YYYY/MM/DD/HH-MM-SS_monitor{N}.jpg``. Capture is sequential
(mss is not safe to drive from several threads at once) and each monitor is
independent — one failing frame never prevents the others from being captured.
"""

from __future__ import annotations

import base64
import shutil
import subprocess
from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from pathlib import Path

import mss
from PIL import Image

from lifescope import framediff
from lifescope.config import Settings
from lifescope.focus import FocusDetector, FocusedMonitor
from lifescope.logging_setup import get_logger
from lifescope.models import MonitorFrame
from lifescope.wayland_env import capture_environ

log = get_logger("capture")

# Grabs a Wayland output as raw PNG bytes (or None if unavailable). ``name`` is an
# output name to shoot a single monitor, or None for the whole layout.
# Injectable so capture_active is unit-testable without a real compositor.
OutputGrabber = Callable[[str | None], bytes | None]

_GRIM_TIMEOUT_SECONDS = 5.0


def grim_grab(output_name: str | None = None) -> bytes | None:
    """Capture a Wayland output via ``grim``; PNG bytes or ``None``.

    With ``output_name`` it shoots that single output; without, the whole layout.
    Runs with a *corrected* Wayland/Hyprland environment so it keeps working after
    a re-login (the systemd unit's pinned signature goes stale). Fails open: a
    missing ``grim``, non-zero exit, timeout, or empty output yield ``None``.
    """
    if shutil.which("grim") is None:
        return None
    cmd = ["grim", "-t", "png"]
    if output_name:
        cmd += ["-o", output_name]
    cmd.append("-")
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=_GRIM_TIMEOUT_SECONDS,
            check=False,
            env=capture_environ(),
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover - env dep
        log.debug("grim capture of %s failed: %s", output_name, exc)
        return None
    if proc.returncode != 0 or not proc.stdout:
        log.debug("grim capture of %s returned no image (rc=%s)", output_name, proc.returncode)
        return None
    return proc.stdout


class MonitorCapturer:
    """Captures monitors as :class:`MonitorFrame` objects.

    Args:
        settings: Runtime settings (image sizing, quality, persistence).
        focus_detector: Resolves the focused output for :meth:`capture_active`.
            Defaults to a real :class:`~lifescope.focus.FocusDetector`.
        output_grabber: Captures a named output as PNG bytes (defaults to
            :func:`grim_grab`). Injected in tests to avoid a real compositor.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        focus_detector: FocusDetector | None = None,
        output_grabber: OutputGrabber | None = None,
    ) -> None:
        self._settings = settings
        self._focus = focus_detector or FocusDetector()
        self._grab = output_grabber or grim_grab
        # Previous screen-diff signature per monitor_index, so each monitor's idle
        # detection is independent and they never cross-contaminate. Populated
        # lazily on first capture of each monitor.
        self._last_signature: dict[int, framediff.Signature] = {}

    def capture_active(self, *, when: datetime | None = None) -> list[MonitorFrame]:
        """Capture only the focused monitor — the screen the user is on.

        Priority is deliberate. Under Wayland ``mss`` captures through XWayland
        and returns **all-black** frames (it cannot see Wayland surfaces), which
        the vision model then hallucinates activity onto — so ``grim`` is tried
        first and ``mss`` is the last resort:

        1. ``grim`` of the focused output, shot **by name** (no geometry mapping).
        2. ``grim`` of the whole layout, when the focused output is unknown but a
           Wayland compositor is present.
        3. ``mss`` of the focused/primary monitor (X11 hosts, or no ``grim``).

        Every candidate is screened by :func:`_is_blank` — an all-black/near-
        uniform frame is dropped rather than analysed. Returns at most one frame;
        an empty list means capture produced nothing usable this cycle.
        """
        when = when or datetime.now()
        focused = self._focus.focused_monitor()

        # 1) Preferred: grab the focused output by name.
        if focused is not None:
            frame = self._grim_frame(focused.name, focused.monitor_id, when)
            if frame is not None:
                return [frame]
            log.debug("grim by-name unavailable/blank for %s; trying layout.", focused.name)

        # 2) No focus info (e.g. stale hyprctl) but grim may still work: shoot all.
        frame = self._grim_frame(None, focused.monitor_id if focused else 0, when)
        if frame is not None:
            return [frame]

        # 3) Last resort: mss (correct on X11; black under Wayland → guarded).
        return self._capture_single_mss(focused, when)

    def _grim_frame(
        self, output_name: str | None, monitor_id: int, when: datetime
    ) -> MonitorFrame | None:
        """One grim capture → decoded, blank-screened, encoded frame (or None)."""
        png = self._grab(output_name)
        if png is None:
            return None
        try:
            image = Image.open(BytesIO(png)).convert("RGB")
        except (OSError, ValueError) as exc:
            log.warning("Could not decode grim capture of %s: %s", output_name, exc)
            return None
        if _is_blank(image):
            log.warning(
                "Discarding blank/black frame from grim (%s) — not analysing it.",
                output_name or "all outputs",
            )
            return None
        return self._encode(image, monitor_id, when)

    def _capture_single_mss(
        self, focused: FocusedMonitor | None, when: datetime
    ) -> list[MonitorFrame]:
        """Capture exactly one monitor through ``mss`` (focused match or primary)."""
        with mss.mss() as sct:
            monitors = sct.monitors[1:] or sct.monitors
            if not monitors:
                return []
            index = _match_focused_index(focused, monitors)
            monitor = monitors[index]
            try:
                raw = sct.grab(monitor)
                image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            except Exception as exc:  # noqa: BLE001 — never crash the daemon
                log.warning("Failed to capture monitor %d: %s", index, exc)
                return []
            if _is_blank(image):
                # Under Wayland this is the norm (XWayland sees only black); refuse
                # to feed the vision model a frame it would only hallucinate on.
                log.warning(
                    "mss frame for monitor %d is blank/black (common under Wayland) "
                    "— discarding. Install 'grim' for real Wayland capture.",
                    index,
                )
                return []
            monitor_id = focused.monitor_id if focused is not None else index
            return [self._encode(image, monitor_id, when)]

    def capture_all(self, *, when: datetime | None = None) -> list[MonitorFrame]:
        """Capture each connected monitor. Returns one frame per monitor.

        Failures on an individual monitor are logged and skipped rather than
        raised, so a flaky display never stops the capture loop.
        """
        when = when or datetime.now()
        frames: list[MonitorFrame] = []

        with mss.mss() as sct:
            # monitors[0] is the virtual "all monitors" bounding box; skip it.
            monitors = sct.monitors[1:] or sct.monitors
            for index, monitor in enumerate(monitors):
                try:
                    raw = sct.grab(monitor)
                    image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                    frames.append(self._encode(image, index, when))
                except Exception as exc:  # noqa: BLE001 — never crash the daemon
                    log.warning("Failed to capture monitor %d: %s", index, exc)

        return frames

    def _encode(self, image: Image.Image, index: int, when: datetime) -> MonitorFrame:
        """Resize → JPEG → base64, and optionally persist to disk.

        Also computes the screen-diff ``changed_fraction`` against this monitor's
        previous frame (per ``index``, so monitors stay independent) and updates
        the stored signature for next time. The fraction is ``None`` on a
        monitor's first capture — there is no baseline to compare against yet.
        """
        width, height = image.size
        max_w = self._settings.max_image_width
        if width > max_w:
            ratio = max_w / float(width)
            image = image.resize((max_w, int(height * ratio)), Image.Resampling.LANCZOS)
            width, height = image.size

        # Screen-diff against the previous capture of this monitor. Signature is
        # taken from the (post-resize) image so it is comparable tick-to-tick.
        sig = framediff.signature(image)
        prev = self._last_signature.get(index)
        changed = None if prev is None else framediff.changed_fraction(prev, sig)
        self._last_signature[index] = sig

        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=self._settings.screenshot_quality)
        jpeg_bytes = buffer.getvalue()
        b64 = base64.b64encode(jpeg_bytes).decode("utf-8")

        saved_path: str | None = None
        if self._settings.save_screenshots:
            saved_path = self._persist(jpeg_bytes, index, when)

        return MonitorFrame(
            monitor_index=index,
            width=width,
            height=height,
            image_b64=b64,
            saved_path=saved_path,
            changed_fraction=changed,
        )

    def _persist(self, jpeg_bytes: bytes, index: int, when: datetime) -> str | None:
        """Write the JPEG under data/screenshots/YYYY/MM/DD/. Best-effort."""
        directory = (
            self._settings.screenshot_dir
            / f"{when.year:04d}"
            / f"{when.month:02d}"
            / f"{when.day:02d}"
        )
        filename = f"{when:%H-%M-%S}_monitor{index}.jpg"
        target = directory / filename
        try:
            directory.mkdir(parents=True, exist_ok=True)
            target.write_bytes(jpeg_bytes)
            return str(target)
        except OSError as exc:
            log.warning("Could not save screenshot %s: %s", target, exc)
            return None


_BLANK_MAX_MEAN = 4.0  # mean luma ≤ this ≈ an all-black frame
_BLANK_MAX_STDDEV = 2.0  # ...and almost no variation across pixels


def _is_blank(image: Image.Image) -> bool:
    """True if ``image`` is effectively a black/uniform frame (nothing to read).

    Guards against the Wayland+XWayland failure where ``mss`` returns pure black:
    such a frame carries no information, and the vision model confabulates plausible
    activity onto it. We treat a frame as blank when it is both very dark *and* has
    almost no pixel-to-pixel variation, so a legitimately dark-themed but populated
    screen (which has edges/text, hence variance) is not falsely dropped.
    """
    from PIL import ImageStat

    stat = ImageStat.Stat(image.convert("L"))
    mean = stat.mean[0]
    stddev = stat.stddev[0]
    return mean <= _BLANK_MAX_MEAN and stddev <= _BLANK_MAX_STDDEV


def _match_focused_index(focused: FocusedMonitor | None, monitors: list[dict]) -> int:
    """Index into ``mss`` ``monitors`` for the focused output (else primary = 0).

    ``mss`` and the compositor order/position monitors differently, so we match on
    logical resolution rather than coordinates: pick the first ``mss`` monitor
    whose ``width``/``height`` equals the focused output's logical size. Falls back
    to the first monitor when there is no focus info or no size match (e.g. two
    identically-sized displays, where capturing the primary is the safe default).
    """
    if focused is None:
        return 0
    for index, monitor in enumerate(monitors):
        if monitor.get("width") == focused.width and monitor.get("height") == focused.height:
            return index
    return 0


def relative_path(path: str | None, root: Path) -> str | None:
    """Return ``path`` relative to ``root`` for tidy storage, if possible."""
    if path is None:
        return None
    try:
        return str(Path(path).relative_to(root))
    except ValueError:
        return path
