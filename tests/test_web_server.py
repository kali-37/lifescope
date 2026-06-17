"""Tests for the web server's media-path resolution (no sockets).

``resolve_media_path`` serves saved screenshots from under ``DATA_DIR``. It is
security-sensitive — it must strictly contain requests to that directory and
refuse traversal, non-images, and missing files — so it is unit-tested directly.
"""

from __future__ import annotations

from pathlib import Path

from lifescope.web.server import resolve_media_path


def _make_shot(root: Path, rel: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"\xff\xd8\xff")  # minimal JPEG-ish bytes
    return target


def test_resolves_a_real_screenshot(tmp_path: Path) -> None:
    _make_shot(tmp_path, "screenshots/2026/06/16/09-00-00_monitor0.jpg")
    resolved = resolve_media_path(tmp_path, "screenshots/2026/06/16/09-00-00_monitor0.jpg")
    assert resolved is not None
    assert resolved.is_file()


def test_blocks_path_traversal(tmp_path: Path) -> None:
    assert resolve_media_path(tmp_path, "../../etc/passwd") is None
    assert resolve_media_path(tmp_path, "screenshots/../../secret.jpg") is None


def test_rejects_non_image_extension(tmp_path: Path) -> None:
    (tmp_path / "lifescope.db").write_bytes(b"data")
    assert resolve_media_path(tmp_path, "lifescope.db") is None


def test_missing_file_returns_none(tmp_path: Path) -> None:
    assert resolve_media_path(tmp_path, "screenshots/nope.jpg") is None


def test_empty_relative_path_returns_none(tmp_path: Path) -> None:
    assert resolve_media_path(tmp_path, "") is None
    assert resolve_media_path(tmp_path, "/") is None


def test_accepts_png_and_webp(tmp_path: Path) -> None:
    _make_shot(tmp_path, "screenshots/a.png")
    _make_shot(tmp_path, "screenshots/b.webp")
    assert resolve_media_path(tmp_path, "screenshots/a.png") is not None
    assert resolve_media_path(tmp_path, "screenshots/b.webp") is not None
