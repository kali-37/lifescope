"""The LifeScope tracker daemon.

A single-threaded loop that, at random intervals, captures every monitor, sends
each frame to the vision client, stores the analysis, and prints a live summary.
It runs until it receives SIGINT/SIGTERM (or the process exits), at which point
it closes the session cleanly.
"""

from __future__ import annotations

import atexit
import contextlib
import os
import random
import signal
import threading
import uuid
from datetime import datetime
from types import FrameType

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from lifescope.activity import ActivityGate, ScreenState
from lifescope.capture import MonitorCapturer, relative_path
from lifescope.config import Settings
from lifescope.credentials import KeyRing
from lifescope.logging_setup import get_logger
from lifescope.models import Analysis, Category, Dopamine, MonitorFrame, Session, Snapshot
from lifescope.runtime_status import StatusSnapshot, StatusWriter
from lifescope.storage import Database
from lifescope.vision import OpenRouterVisionClient

log = get_logger("tracker")

_CATEGORY_STYLE = {
    Category.DEEP_WORK: "bold green",
    Category.LEARNING: "cyan",
    Category.COMMUNICATION: "blue",
    Category.DISTRACTION: "bold red",
    Category.BREAK: "dim",
}
_DOPAMINE_STYLE = {Dopamine.LOW: "green", Dopamine.MEDIUM: "yellow", Dopamine.HIGH: "bold red"}


def make_bar(value: int, max_val: int = 100, width: int = 20) -> str:
    """A simple unicode progress bar, e.g. ``████████░░░░``."""
    value = max(0, min(max_val, value))
    filled = int((value / max_val) * width) if max_val else 0
    return "█" * filled + "░" * (width - filled)


class Tracker:
    """Owns the capture → analyse → store loop for one daemon run."""

    def __init__(
        self,
        settings: Settings,
        database: Database,
        capturer: MonitorCapturer,
        vision: OpenRouterVisionClient,
        keyring: KeyRing,
        *,
        console: Console | None = None,
        activity_gate: ActivityGate | None = None,
        status_writer: StatusWriter | None = None,
    ) -> None:
        self._settings = settings
        self._db = database
        self._capturer = capturer
        self._vision = vision
        self._ring = keyring
        self._console = console or Console()
        self._gate = activity_gate or ActivityGate()
        self._status = status_writer or StatusWriter(settings.status_path)

        self._session = Session(session_id=str(uuid.uuid4()), started_at=datetime.now())
        self._stop = threading.Event()
        # Seed with the configured cadence so the very first snapshot is weighted
        # by a real interval instead of 0 minutes.
        self._last_interval_minutes = settings.min_interval_minutes
        self._monitors_seen = 0
        self._paused = False
        self._next_capture_eta: str | None = None
        self._last_capture_at: str | None = None
        self._alerts_per_day: dict[str, int] = {}
        self._shutdown_done = False

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    def run(self) -> None:
        """Run the loop until stopped. Blocks the calling thread."""
        self._install_signal_handlers()
        atexit.register(self._shutdown)

        self._db.start_session(self._session)
        self._banner()
        self._write_status(state="starting")

        try:
            while not self._stop.is_set():
                if not self._await_active():
                    break  # stop requested while paused
                self._tick()
                if self._stop.is_set():
                    break
                minutes = self._sleep_until_next_capture()
                self._last_interval_minutes = minutes
        finally:
            self._shutdown()

    def request_stop(self) -> None:
        self._stop.set()

    # ── Activity gate (monitor sleep / lock) ──────────────────────────────────
    def _await_active(self) -> bool:
        """Block until the screen is capturable. Return False if stop requested.

        When :attr:`Settings.pause_when_idle` is on, this polls the
        :class:`ActivityGate` and parks the loop while the display is asleep or
        the session is locked, resuming the moment it wakes. The poll is an
        interruptible wait on the stop event, so shutdown is immediate.
        """
        if not self._settings.pause_when_idle:
            return not self._stop.is_set()

        announced = False
        while not self._stop.is_set():
            state = self._gate.current_state()
            if state.should_capture:
                if self._paused:
                    self._paused = False
                    self._console.print(
                        f"[green]▶[/green]  Screen active again "
                        f"([dim]{state.value}[/dim]) — resuming capture.\n"
                    )
                return True

            if not announced:
                self._console.print(
                    f"[yellow]⏸[/yellow]  Screen [bold]{state.value}[/bold] — "
                    f"pausing capture until it wakes."
                )
                announced = True
            self._paused = True
            self._write_status(state=state.value)
            self._stop.wait(timeout=self._settings.idle_poll_seconds)
        return False

    # ── One capture cycle ─────────────────────────────────────────────────────
    def _tick(self) -> None:
        when = datetime.now()
        active_only = self._settings.active_monitor_only
        label = "focused monitor" if active_only else "all monitors"
        self._console.print(
            f"[dim]\\[{when:%H:%M:%S}][/dim] 📸  Capturing {label}...", highlight=False
        )
        frames = (
            self._capturer.capture_active(when=when)
            if active_only
            else self._capturer.capture_all(when=when)
        )
        if not frames:
            log.warning("No monitors captured this cycle.")
            return

        self._monitors_seen = len(frames)
        for frame in frames:
            self._console.print(
                f"           Monitor {frame.monitor_index} → "
                f"{frame.width}×{frame.height} @ {self._settings.screenshot_quality}% JPEG",
                highlight=False,
            )

        for frame in frames:
            # Screen-diff idle gate: a virtually unchanged screen has nothing new
            # for the model to read, so skip the (paid) vision call and record a
            # lightweight idle row instead. The biggest token saver in the loop.
            if self._is_idle_frame(frame):
                analysis = Analysis.idle()
                self._store(frame, analysis, when, is_idle=True)
                self._render_idle(frame)
                continue
            analysis = self._vision.analyze(frame.image_b64)
            self._store(frame, analysis, when)
            self._render_analysis(frame, analysis)
            if analysis.discipline_alert and self._settings.discipline_alert_enabled:
                self._render_alert(frame, analysis, when)

        self._last_capture_at = when.isoformat(timespec="seconds")
        self._write_status(state=ScreenState.ACTIVE.value)

    def _is_idle_frame(self, frame: MonitorFrame) -> bool:
        """True when the idle gate should skip the vision call for ``frame``.

        Requires the gate to be enabled, a known change fraction (``None`` means
        first capture of this monitor — always analyse), and that fraction to be
        below the configured threshold (i.e. the screen barely changed).
        """
        return (
            self._settings.idle_skip_ai
            and frame.changed_fraction is not None
            and frame.changed_fraction < self._settings.idle_diff_threshold
        )

    def _store(
        self, frame: MonitorFrame, analysis: Analysis, when: datetime, *, is_idle: bool = False
    ) -> None:
        snapshot = Snapshot(
            timestamp=when,
            monitor_index=frame.monitor_index,
            analysis=analysis,
            session_id=self._session.session_id,
            interval_minutes=self._last_interval_minutes,
            screenshot_path=relative_path(frame.saved_path, self._settings.data_dir),
            is_idle=is_idle,
        )
        try:
            self._db.insert_snapshot(snapshot)
            self._session.total_snaps += 1
        except Exception as exc:  # noqa: BLE001 — storage hiccup must not kill the daemon
            log.error("Failed to store snapshot: %s", exc)

    # ── Sleep ─────────────────────────────────────────────────────────────────
    def _sleep_until_next_capture(self) -> int:
        minutes = random.randint(
            self._settings.min_interval_minutes, self._settings.max_interval_minutes
        )
        next_at = datetime.now().replace(microsecond=0)
        eta_dt = datetime.fromtimestamp(next_at.timestamp() + minutes * 60)
        self._next_capture_eta = eta_dt.isoformat(timespec="seconds")
        self._console.print(
            f"[dim]\\[{next_at:%H:%M:%S}][/dim] ⏳  Next capture in "
            f"[bold]{minutes}[/bold] minutes  ({eta_dt:%H:%M:%S})\n",
            highlight=False,
        )
        self._last_interval_minutes = minutes
        self._write_status(state=ScreenState.ACTIVE.value)
        # Interruptible sleep: returns immediately when stop is signalled.
        self._stop.wait(timeout=minutes * 60)
        return minutes

    # ── Rendering ─────────────────────────────────────────────────────────────
    def _banner(self) -> None:
        keys = len(self._ring)
        self._console.print(
            Panel.fit(
                Text.from_markup(
                    f"[bold]LifeScope[/bold] tracker started\n"
                    f"session [cyan]{self._session.session_id[:8]}[/cyan] · "
                    f"{keys} API key{'s' if keys != 1 else ''} in rotation · "
                    f"interval {self._settings.min_interval_minutes}–"
                    f"{self._settings.max_interval_minutes} min"
                ),
                border_style="green",
            )
        )

    def _render_analysis(self, frame: MonitorFrame, a: Analysis) -> None:
        cat_style = _CATEGORY_STYLE.get(a.category, "white")
        dop_style = _DOPAMINE_STYLE.get(a.dopamine_level, "white")
        table = Table.grid(padding=(0, 1))
        table.add_column(justify="right", style="dim")
        table.add_column()
        table.add_row("Activity", a.activity)
        table.add_row("Category", Text(a.category.value, style=cat_style))
        table.add_row("App", a.app_name)
        table.add_row(
            "Focus", f"{a.focus_score}/100  [green]{make_bar(a.focus_score)}[/green]"
        )
        table.add_row("Dopamine", Text(a.dopamine_level.value.upper(), style=dop_style))
        if a.tags:
            table.add_row("Tags", ", ".join(a.tags))
        title = f"Monitor {frame.monitor_index}"
        if a.parse_error:
            title += "  [red](parse error)[/red]"
        self._console.print(Panel(table, title=title, border_style=cat_style, expand=False))

    def _render_idle(self, frame: MonitorFrame) -> None:
        pct = (frame.changed_fraction or 0.0) * 100
        self._console.print(
            f"           [dim]Monitor {frame.monitor_index} → idle "
            f"({pct:.1f}% changed) — vision skipped, tokens saved.[/dim]",
            highlight=False,
        )

    def _render_alert(self, frame: MonitorFrame, a: Analysis, when: datetime) -> None:
        day = when.date().isoformat()
        self._alerts_per_day[day] = self._alerts_per_day.get(day, 0) + 1
        count = self._alerts_per_day[day]
        body = Text.from_markup(
            f"Monitor {frame.monitor_index}: [bold]{a.activity}[/bold]\n"
            f"Focus: {a.focus_score}/100  |  Dopamine: {a.dopamine_level.value.upper()}  |  "
            f"App: {a.app_name}\n"
            f"You've triggered [bold]{count}[/bold] alert{'s' if count != 1 else ''} today."
        )
        self._console.print(
            Panel(body, title="⚠️  DISCIPLINE ALERT", border_style="bold red", expand=False)
        )

    # ── Status heartbeat ──────────────────────────────────────────────────────
    def _snapshot_status(self, *, state: str, running: bool = True) -> StatusSnapshot:
        paused = state in (ScreenState.LOCKED.value, ScreenState.DISPLAY_OFF.value)
        return StatusSnapshot(
            state=state,
            running=running,
            paused=paused,
            pid=os.getpid(),
            session_id=self._session.session_id,
            started_at=self._session.started_at.isoformat(timespec="seconds"),
            last_capture_at=self._last_capture_at,
            next_capture_eta=None if paused else self._next_capture_eta,
            interval_minutes=self._last_interval_minutes,
            snapshots_this_session=self._session.total_snaps,
            monitors=self._monitors_seen,
            keys_total=len(self._ring),
            keys_available=self._ring.available_count(),
            key_stats=self._ring.stats(),
        )

    def _write_status(self, *, state: str) -> None:
        self._status.write(self._snapshot_status(state=state))

    # ── Shutdown ──────────────────────────────────────────────────────────────
    def _install_signal_handlers(self) -> None:
        for signame in ("SIGINT", "SIGTERM", "SIGBREAK"):
            sig = getattr(signal, signame, None)
            if sig is None:
                continue
            # Not on the main thread, or unsupported on this platform → ignore.
            with contextlib.suppress(ValueError, OSError):
                signal.signal(sig, self._handle_signal)

    def _handle_signal(self, signum: int, _frame: FrameType | None) -> None:
        self._console.print("\n[bold]LifeScope[/bold] shutting down gracefully...")
        self._stop.set()

    def _shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        try:
            self._db.end_session(self._session.session_id, datetime.now())
        except Exception as exc:  # noqa: BLE001
            log.error("Error ending session: %s", exc)
        with contextlib.suppress(Exception):
            self._status.clear(self._snapshot_status(state="stopped", running=False))
        self._console.print(
            f"[green]✓[/green] Session [cyan]{self._session.session_id[:8]}[/cyan] closed · "
            f"{self._session.total_snaps} snapshots recorded."
        )
