"""Tests for the pure screen-diff core (lifescope.framediff)."""

from __future__ import annotations

from PIL import Image

from lifescope import framediff


def _solid(color: int, size: tuple[int, int] = (200, 150)) -> Image.Image:
    return Image.new("L", size, color)


class TestSignature:
    def test_signature_length_is_thumb_squared(self) -> None:
        sig = framediff.signature(_solid(128))
        assert len(sig) == framediff.THUMB_SIZE * framediff.THUMB_SIZE

    def test_signature_is_deterministic(self) -> None:
        img = Image.new("RGB", (300, 200), (10, 20, 30))
        assert framediff.signature(img) == framediff.signature(img.copy())

    def test_signature_converts_to_grayscale(self) -> None:
        # A solid mid-gray RGB image yields a uniform luma signature.
        sig = framediff.signature(Image.new("RGB", (64, 64), (100, 100, 100)))
        assert set(sig) == {100}


class TestChangedFraction:
    def test_identical_signatures_are_zero(self) -> None:
        sig = framediff.signature(_solid(120))
        assert framediff.changed_fraction(sig, sig) == 0.0

    def test_no_previous_is_fully_changed(self) -> None:
        sig = framediff.signature(_solid(120))
        assert framediff.changed_fraction(None, sig) == 1.0

    def test_black_to_white_is_fully_changed(self) -> None:
        black = framediff.signature(_solid(0))
        white = framediff.signature(_solid(255))
        assert framediff.changed_fraction(black, white) == 1.0

    def test_size_mismatch_is_fully_changed(self) -> None:
        # Differing signature lengths (a resolution change) → treat as all-new.
        short = (0, 0, 0)
        long_ = framediff.signature(_solid(0))
        assert framediff.changed_fraction(short, long_) == 1.0

    def test_small_uniform_shift_below_pixel_delta_is_idle(self) -> None:
        # A whole-screen luma nudge smaller than PIXEL_DELTA counts as unchanged,
        # so compression/resampling jitter does not register as activity.
        base = framediff.signature(_solid(120))
        nudged = framediff.signature(_solid(120 + framediff.PIXEL_DELTA - 1))
        assert framediff.changed_fraction(base, nudged) == 0.0

    def test_large_uniform_shift_above_pixel_delta_is_changed(self) -> None:
        base = framediff.signature(_solid(120))
        shifted = framediff.signature(_solid(120 + framediff.PIXEL_DELTA + 5))
        assert framediff.changed_fraction(base, shifted) == 1.0

    def test_partial_change_is_fractional(self) -> None:
        # Half the image flipped from black to white → ~50% of cells changed.
        base = Image.new("L", (64, 64), 0)
        half = base.copy()
        for y in range(64):
            for x in range(32):  # left half → white
                half.putpixel((x, y), 255)
        frac = framediff.changed_fraction(
            framediff.signature(base), framediff.signature(half)
        )
        assert 0.4 < frac < 0.6
