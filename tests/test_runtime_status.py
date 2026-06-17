"""Tests for the atomic status heartbeat the dashboard reads."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from lifescope.runtime_status import (
    STALE_AFTER_SECONDS,
    StatusSnapshot,
    StatusWriter,
    read_status,
)


def test_write_then_read_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    writer = StatusWriter(path)
    snap = StatusSnapshot(state="active", running=True, snapshots_this_session=7, keys_total=4)
    writer.write(snap)

    data = read_status(path)
    assert data["state"] == "active"
    assert data["running"] is True
    assert data["snapshots_this_session"] == 7
    assert data["keys_total"] == 4
    assert data["stale"] is False
    assert "updated_at" in data and data["updated_at"]


def test_read_missing_file_returns_not_running(tmp_path: Path) -> None:
    data = read_status(tmp_path / "absent.json")
    assert data["running"] is False
    assert data["state"] == "stopped"
    assert data["stale"] is True


def test_read_corrupt_file_returns_not_running(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    path.write_text("{ this is not json", encoding="utf-8")
    data = read_status(path)
    assert data["running"] is False
    assert data["stale"] is True


def test_stale_heartbeat_marked_not_running(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    old = datetime.now() - timedelta(seconds=STALE_AFTER_SECONDS + 60)
    payload = StatusSnapshot(state="active", running=True).to_dict()
    payload["updated_at"] = old.isoformat(timespec="seconds")
    path.write_text(json.dumps(payload), encoding="utf-8")

    data = read_status(path)
    assert data["stale"] is True
    assert data["running"] is False
    assert data["state"] == "stopped"


def test_clear_marks_stopped(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    writer = StatusWriter(path)
    snap = StatusSnapshot(state="active", running=True, paused=False)
    writer.clear(snap)

    data = read_status(path)
    assert data["running"] is False
    assert data["paused"] is False
    assert data["state"] == "stopped"


def test_write_is_atomic_no_temp_left_behind(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    writer = StatusWriter(path)
    writer.write(StatusSnapshot())
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith(".status-")]
    assert leftovers == []
