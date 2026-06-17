"""A tiny, atomically-written heartbeat the dashboard reads to show liveness.

The tracker daemon and the web dashboard are separate processes (the daemon may
be a systemd service; the dashboard a short-lived ``lifescope dashboard``). They
share nothing but the data directory, so the daemon drops a small JSON heartbeat
at ``data/status.json`` every cycle and the dashboard reads it for the live
"daemon status" panel (running? paused for monitor sleep? when was the last
capture? how are the API keys holding up?).

Writes are atomic (temp file + ``os.replace``) so a reader never observes a
half-written file. Reads tolerate a missing or corrupt file by returning a
well-formed "unknown / not running" payload — the dashboard always has something
valid to render.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from lifescope.logging_setup import get_logger

log = get_logger("status")

# A heartbeat older than this many seconds means the daemon is presumed dead.
STALE_AFTER_SECONDS = 1800


@dataclass(slots=True)
class StatusSnapshot:
    """Everything the dashboard needs to describe the daemon at a glance."""

    state: str = "stopped"  # ScreenState value, "starting", "stopped", "paused"
    running: bool = False
    paused: bool = False
    pid: int | None = None
    session_id: str | None = None
    started_at: str | None = None
    updated_at: str | None = None
    last_capture_at: str | None = None
    next_capture_eta: str | None = None
    interval_minutes: int = 0
    snapshots_this_session: int = 0
    monitors: int = 0
    keys_total: int = 0
    keys_available: int = 0
    key_stats: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StatusWriter:
    """Owns ``status.json`` for one daemon run and writes it atomically."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, snapshot: StatusSnapshot) -> None:
        """Atomically persist ``snapshot``; never raises (logs on failure)."""
        snapshot.updated_at = datetime.now().isoformat(timespec="seconds")
        payload = json.dumps(snapshot.to_dict(), indent=2)
        try:
            self._atomic_write(payload)
        except OSError as exc:  # pragma: no cover - disk failure path
            log.debug("could not write status heartbeat: %s", exc)

    def clear(self, snapshot: StatusSnapshot) -> None:
        """Mark the daemon stopped on shutdown (keeps last counts for context)."""
        snapshot.running = False
        snapshot.paused = False
        snapshot.state = "stopped"
        snapshot.next_capture_eta = None
        self.write(snapshot)

    def _atomic_write(self, payload: str) -> None:
        fd, tmp = tempfile.mkstemp(
            dir=str(self._path.parent), prefix=".status-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self._path)
        except BaseException:
            with _suppress_oserror():
                os.unlink(tmp)
            raise


def read_status(path: str | Path) -> dict[str, Any]:
    """Read ``status.json`` for the dashboard, tolerating missing/corrupt files.

    Returns the parsed payload augmented with a computed ``stale`` flag (True if
    the heartbeat is older than :data:`STALE_AFTER_SECONDS`). A missing or
    unreadable file yields a valid "not running" snapshot.
    """
    p = Path(path)
    if not p.exists():
        return _not_running()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return _not_running()
    if not isinstance(data, dict):
        return _not_running()

    data["stale"] = _is_stale(data.get("updated_at"))
    if data["stale"]:
        data["running"] = False
        data["state"] = "stopped"
    return data


def _is_stale(updated_at: str | None) -> bool:
    if not updated_at:
        return True
    try:
        ts = datetime.fromisoformat(updated_at)
    except (ValueError, TypeError):
        return True
    return (datetime.now() - ts).total_seconds() > STALE_AFTER_SECONDS


def _not_running() -> dict[str, Any]:
    snap = StatusSnapshot()
    out = snap.to_dict()
    out["stale"] = True
    return out


class _suppress_oserror:
    """Local contextlib.suppress(OSError) without importing contextlib here."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return exc_type is not None and issubclass(exc_type, OSError)  # type: ignore[arg-type]
