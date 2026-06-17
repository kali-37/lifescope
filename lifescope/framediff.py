"""Screen-diff idle detection — the token saver.

When the focused screen is virtually identical to the previous capture, there is
nothing new for the vision model to read, so the tracker can skip the (paid) API
call and store a lightweight idle row instead. This module is the pure, fast core
of that decision: it reduces a frame to a tiny grayscale *signature* and reports
the fraction of that signature that changed since last time.

Design notes:

* **Pillow-only, no numpy.** The signature is a 32x32 grayscale thumbnail — 1024
  cells — so a plain Python comparison loop costs microseconds. Keeping the core
  install slim (numpy lives only in the optional ``[webcam]`` extra) matters more
  here than shaving a sub-millisecond diff.
* **Downscaling is the noise filter.** Resizing to a thumbnail averages away
  cursor blinks, anti-aliasing jitter, and single-pixel changes, so only a
  *meaningful* visual change (a new window, scrolled text, a video frame) pushes
  the changed-fraction above the idle threshold.
* **Pure functions, no I/O.** Trivially unit-testable; the capturer owns the
  per-monitor previous-signature state.
"""

from __future__ import annotations

from PIL import Image

# Edge length of the square grayscale thumbnail the signature is built from.
# 32 -> 1024 cells: enough spatial resolution to notice a changed region, small
# enough that the per-cell comparison is effectively free.
THUMB_SIZE = 32

# Per-cell luma delta (on the 0..255 scale) that counts a cell as "changed". A
# small non-zero value absorbs JPEG/compression and resampling noise so a static
# screen reads as ~0% changed rather than a few percent of flicker.
PIXEL_DELTA = 16

# A frame signature: the row-major grayscale values of the downscaled thumbnail.
Signature = tuple[int, ...]


def signature(image: Image.Image) -> Signature:
    """Reduce an image to a small, comparable grayscale signature.

    Converts to luminance and downscales to ``THUMB_SIZE`` square with bilinear
    resampling (which averages neighbouring pixels, smoothing out noise). The
    result is a deterministic tuple of 0..255 values.
    """
    thumb = image.convert("L").resize((THUMB_SIZE, THUMB_SIZE), Image.Resampling.BILINEAR)
    # An "L" image is one byte per pixel, so the raw bytes ARE the luma values —
    # tuple(bytes) yields ints. Faster than getdata() and not deprecated.
    return tuple(thumb.tobytes())


def changed_fraction(
    prev: Signature | None, curr: Signature, *, pixel_delta: int = PIXEL_DELTA
) -> float:
    """Fraction (0.0..1.0) of the signature that changed from ``prev`` to ``curr``.

    Returns ``1.0`` (treat as fully changed → never idle, always analyse) when
    there is no previous signature or the two signatures differ in length — the
    latter happens when the monitor resolution changed, which we conservatively
    treat as "everything is new" rather than risk a false idle. A return below the
    configured ``IDLE_DIFF_THRESHOLD`` means the screen is effectively static.
    """
    if prev is None or not curr or len(prev) != len(curr):
        return 1.0
    # Lengths are equal here (guarded above), so strict zip is safe and explicit.
    changed = sum(1 for a, b in zip(prev, curr, strict=True) if abs(a - b) > pixel_delta)
    return changed / len(curr)
