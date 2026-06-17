"""Render and export the report dict produced by :mod:`lifescope.analytics.queries`.

Everything visual goes through a :class:`rich.console.Console`; this module never
calls the builtin ``print``. The renderer mirrors the "Full Report Output
Structure" and "Section Filter Behavior" table in ``what_to.md``.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from lifescope.analytics.ranges import RangeSpec
from lifescope.storage import Database

# ── Rendering tunables (no magic numbers in the body) ────────────────────────
_BAR_WIDTH = 24
_BAR_FILLED = "█"
_BAR_EMPTY = "░"
_FOCUS_MAX = 100
_RULE = "━" * 64

# Focus thresholds used for status glyphs and streak math.
_FOCUS_GOOD = 60  # day counts as "focused" / gets a ✓ above this
# Alert tolerance for a "clean" discipline day.
_DISCIPLINE_ALERT_TOLERANCE = 2

# Health recommendation cadence (minutes) referenced in the panel.
_BREAK_RECOMMENDATION_MIN = 60

# Valid --section filters and the canonical full-report order.
SECTIONS = (
    "focus",
    "distraction",
    "dopamine",
    "health",
    "deep_work",
    "learning",
    "apps",
)

# Per-category styling for the time-breakdown bars.
_CATEGORY_STYLE = {
    "deep_work": "bold green",
    "learning": "cyan",
    "communication": "blue",
    "distraction": "red",
    "break": "dim",
}
_DOPAMINE_STYLE = {"low": "green", "medium": "yellow", "high": "red"}


def make_bar(value: float, max_value: float, width: int = _BAR_WIDTH) -> str:
    """Build a fixed-width ``█``/``░`` bar for ``value`` relative to ``max_value``.

    Args:
        value: The measured quantity.
        max_value: The quantity that fills the whole bar.
        width: Total number of cells in the bar.

    Returns:
        A ``width``-character string of filled then empty block glyphs.
    """
    if max_value <= 0 or width <= 0:
        return _BAR_EMPTY * max(0, width)
    ratio = max(0.0, min(1.0, value / max_value))
    filled = int(round(ratio * width))
    filled = max(0, min(width, filled))
    return _BAR_FILLED * filled + _BAR_EMPTY * (width - filled)


def _rule(console: Console) -> None:
    console.print(Text(_RULE, style="dim"))


def _focus_glyph(avg_focus: int) -> Text:
    """``✓`` (green) when focused, ``⚠`` (yellow) otherwise."""
    if avg_focus >= _FOCUS_GOOD:
        return Text("✓", style="green")
    return Text("⚠", style="yellow")


# ── Header ───────────────────────────────────────────────────────────────────
def _render_header(console: Console, report: dict[str, Any]) -> None:
    label = report["meta"].get("label", "LifeScope")
    console.print(
        Panel(
            Text(f"LifeScope  ·  {label}", justify="center", style="bold white"),
            border_style="bright_blue",
            padding=(0, 2),
        )
    )


# ── Sections ───────────────────────────────────────────────────────────────
def _render_overview(console: Console, report: dict[str, Any]) -> None:
    ov = report["overview"]
    console.print(Text("📊  OVERVIEW", style="bold"))
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim")
    table.add_column(style="bold")
    table.add_row("Total tracked time", ov["hours_str"])
    table.add_row("Screenshots taken", str(ov["screenshots"]))
    table.add_row("Monitors analyzed", str(ov["monitors"]))
    table.add_row("Avg focus score", f"{ov['avg_focus']}/100")
    table.add_row("Sessions", str(ov["sessions"]))
    console.print(table)


def _render_time_breakdown(console: Console, report: dict[str, Any]) -> None:
    rows = report["time_breakdown"]
    console.print(Text("🎯  TIME BREAKDOWN", style="bold"))
    if not rows:
        console.print(Text("    (no tracked time in range)", style="dim"))
        return
    max_minutes = max((r["minutes"] for r in rows), default=0)
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold", min_width=14)
    table.add_column()
    table.add_column(justify="right")
    table.add_column(justify="right", style="dim")
    for r in rows:
        style = _CATEGORY_STYLE.get(r["category"], "white")
        bar = Text(make_bar(r["minutes"], max_minutes), style=style)
        table.add_row(r["category"], bar, r["hours_str"], f"{r['pct']}%")
    console.print(table)


def _render_dopamine(console: Console, report: dict[str, Any]) -> None:
    rows = report["dopamine"]
    console.print(Text("🧠  DOPAMINE PROFILE", style="bold"))
    descriptions = {
        "low": "deep work · builds focus",
        "medium": "learning · moderate drain",
        "high": "distraction · ruins focus",
    }
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold", min_width=8)
    table.add_column(style="dim", min_width=26)
    table.add_column(justify="right", min_width=5)
    table.add_column()
    for r in rows:
        style = _DOPAMINE_STYLE.get(r["level"], "white")
        bar = Text(make_bar(r["pct"], _FOCUS_MAX), style=style)
        table.add_row(
            Text(r["level"].capitalize(), style=style),
            f"({descriptions.get(r['level'], '')})",
            f"{r['pct']}%",
            bar,
        )
    console.print(table)


def _render_daily_focus(console: Console, report: dict[str, Any]) -> None:
    rows = report["daily_focus"]
    console.print(Text("📈  DAILY FOCUS SCORES", style="bold"))
    if not rows:
        console.print(Text("    (no data in range)", style="dim"))
        return
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold", min_width=12)
    table.add_column()
    table.add_column(justify="right", min_width=3)
    table.add_column()
    for r in rows:
        focus = r["avg_focus"]
        bar_style = "green" if focus >= _FOCUS_GOOD else "yellow"
        bar = Text(make_bar(focus, _FOCUS_MAX), style=bar_style)
        label = f"{r['weekday']} {r['date'][5:]}".strip()
        marker = _focus_glyph(focus)
        if r["alerts"]:
            marker = Text.assemble(
                marker, Text(f"  ({r['alerts']} alerts)", style="dim")
            )
        table.add_row(label, bar, str(focus), marker)
    console.print(table)


def _render_alerts(console: Console, report: dict[str, Any]) -> None:
    alerts = report["alerts"]
    console.print(Text("⚠️  DISCIPLINE ALERTS", style="bold red"))
    console.print(Text(f"    Total this period : {alerts['total']}", style="bold"))
    if alerts["offenders"]:
        table = Table.grid(padding=(0, 2))
        table.add_column(style="bold", min_width=22)
        table.add_column(justify="right")
        table.add_column(justify="right", style="dim")
        for off in alerts["offenders"]:
            table.add_row(
                off["app"], f"{off['count']} alerts", f"{off['pct']}%"
            )
        console.print(table)
    window = alerts["peak_window"]
    console.print(
        Text(
            f"    Peak distraction window : {window or 'n/a'}",
            style="dim",
        )
    )


def _render_top_activities(console: Console, report: dict[str, Any]) -> None:
    rows = report["top_activities"]
    console.print(Text("🔥  TOP ACTIVITIES", style="bold"))
    if not rows:
        console.print(Text("    (no activities in range)", style="dim"))
        return
    max_minutes = max((r["minutes"] for r in rows), default=0)
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim", justify="right", min_width=3)
    table.add_column(style="bold", min_width=26)
    table.add_column(justify="right")
    table.add_column()
    for idx, r in enumerate(rows, start=1):
        bar = Text(make_bar(r["minutes"], max_minutes), style="cyan")
        table.add_row(f"#{idx}", r["activity"], r["hours_str"], bar)
    console.print(table)


def _render_apps(console: Console, report: dict[str, Any]) -> None:
    rows = report["apps"]
    console.print(Text("🖥️   APP USAGE", style="bold"))
    if not rows:
        console.print(Text("    (no app data in range)", style="dim"))
        return
    table = Table(show_edge=False, box=None, padding=(0, 2))
    table.add_column("App", style="bold")
    table.add_column("Time", justify="right")
    table.add_column("Avg focus", justify="right")
    table.add_column("Snaps", justify="right", style="dim")
    for r in rows:
        table.add_row(
            r["app_name"], r["hours_str"], f"{r['avg_focus']}/100", str(r["cnt"])
        )
    console.print(table)


def _render_health(console: Console, report: dict[str, Any]) -> None:
    h = report["health"]
    console.print(Text("🏥  HEALTH SECTION", style="bold"))
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim", min_width=26)
    table.add_column(style="bold")

    def _fmt(value: Any, suffix: str = "") -> str:
        return "n/a" if value is None else f"{value}{suffix}"

    table.add_row("Sessions/day", _fmt(h["sessions_per_day"], " avg"))
    table.add_row("Avg session length", _fmt(h["avg_session_len_str"]))
    table.add_row(
        "Late-night snapshots",
        f"{h['late_night_count']}  (after 11 PM)",
    )
    table.add_row("Longest stretch no break", _fmt(h["longest_stretch_str"]))
    console.print(table)
    console.print(
        Text(
            f"    Recommendation : Set a {_BREAK_RECOMMENDATION_MIN}-min break "
            "reminder.",
            style="dim",
        )
    )


def _render_insights(console: Console, report: dict[str, Any]) -> None:
    ins = report["insights"]
    console.print(Text("💡  INSIGHTS & PATTERNS", style="bold"))
    peak = ins.get("peak_focus_hours")
    worst = ins.get("worst_hours")
    mva = ins.get("morning_vs_afternoon")
    lines: list[str] = []
    if peak:
        lines.append(
            f"• Peak focus hours     : {peak['window']}  (avg score {peak['avg_focus']})"
        )
    if worst:
        lines.append(
            f"• Worst hours          : {worst['window']}  (avg score {worst['avg_focus']})"
        )
    if mva:
        lines.append(
            f"• Morning vs afternoon : {mva['delta_pct']}% more focused in "
            f"{mva['more_focused']}"
        )
    if not lines:
        lines.append("• Not enough data yet for pattern detection.")
    for line in lines:
        console.print(Text(f"    {line}"))


def _render_discipline_score(console: Console, report: dict[str, Any]) -> None:
    score = report["discipline_score"]
    style = "bold green" if score >= _FOCUS_GOOD else "bold yellow"
    console.print(Text(f"🏆  DISCIPLINE SCORE: {score}/100", style=style))
    console.print(
        Text(
            f"    You maintained deep-work discipline {score}% of tracked time.",
            style="dim",
        )
    )


# ── Section dispatch ─────────────────────────────────────────────────────────
# Maps a --section flag to the builder(s) that render it.
def _render_deep_work(console: Console, report: dict[str, Any]) -> None:
    _render_category_focus(console, report, "deep_work", "🎯  DEEP WORK")


def _render_learning(console: Console, report: dict[str, Any]) -> None:
    _render_category_focus(console, report, "learning", "📚  LEARNING")


def _render_category_focus(
    console: Console, report: dict[str, Any], category: str, title: str
) -> None:
    console.print(Text(title, style="bold"))
    rows = [r for r in report["time_breakdown"] if r["category"] == category]
    if not rows:
        console.print(Text(f"    (no {category} time in range)", style="dim"))
        return
    total = report["overview"]["total_minutes"]
    for r in rows:
        bar = Text(make_bar(r["minutes"], total or r["minutes"]), style="green")
        console.print(
            Text.assemble(
                Text(f"    {r['category']:<14}"),
                bar,
                Text(f"  {r['hours_str']}  {r['pct']}%"),
            )
        )


_SECTION_RENDERERS: dict[str, Callable[[Console, dict[str, Any]], None]] = {
    "focus": _render_daily_focus,
    "distraction": _render_alerts,
    "dopamine": _render_dopamine,
    "health": _render_health,
    "deep_work": _render_deep_work,
    "learning": _render_learning,
    "apps": _render_apps,
}

# Order of sections in the full report.
_FULL_REPORT_ORDER: list[Callable[[Console, dict[str, Any]], None]] = [
    _render_overview,
    _render_time_breakdown,
    _render_dopamine,
    _render_daily_focus,
    _render_alerts,
    _render_top_activities,
    _render_health,
    _render_insights,
    _render_discipline_score,
]


def render_report(
    console: Console, report: dict[str, Any], section: str | None = None
) -> None:
    """Render ``report`` to ``console``.

    When ``section`` is ``None`` the full report is rendered (every section,
    in canonical order, separated by rules). When ``section`` names one of
    :data:`SECTIONS`, only the header plus that single section is shown.

    Args:
        console: The rich console to write to.
        report: A dict produced by :func:`lifescope.analytics.queries.build_report`.
        section: Optional section filter (see :data:`SECTIONS`).

    Raises:
        ValueError: If ``section`` is provided but not a known section.
    """
    _render_header(console, report)
    console.print()

    if section is not None:
        renderer = _SECTION_RENDERERS.get(section)
        if renderer is None:
            valid = ", ".join(SECTIONS)
            raise ValueError(f"Unknown section {section!r}. Choose one of: {valid}.")
        renderer(console, report)
        return

    for index, renderer in enumerate(_FULL_REPORT_ORDER):
        if index:
            _rule(console)
        renderer(console, report)


# ── Streaks ───────────────────────────────────────────────────────────────
def _consecutive_runs(
    rows: list[dict[str, Any]], predicate: Callable[[dict[str, Any]], bool]
) -> tuple[int, int]:
    """Return ``(current, longest)`` run lengths where ``predicate`` holds.

    ``rows`` must be ordered by date ascending. The *current* run is the trailing
    run that includes the final row; if the final row fails the predicate the
    current run is ``0``.
    """
    longest = 0
    run = 0
    current = 0
    for index, row in enumerate(rows):
        if predicate(row):
            run += 1
            longest = max(longest, run)
        else:
            run = 0
        if index == len(rows) - 1:
            current = run
    return current, longest


def render_streaks(console: Console, db: Database) -> None:
    """Compute and render focus and discipline streaks across all data.

    A *focus streak* counts consecutive days whose average focus exceeds
    :data:`_FOCUS_GOOD`. A *discipline streak* counts consecutive days with at
    most :data:`_DISCIPLINE_ALERT_TOLERANCE` discipline alerts.

    Args:
        console: The rich console to write to.
        db: An open database; :meth:`Database.all_daily_focus` is queried.
    """
    rows = db.all_daily_focus()

    focus_current, focus_longest = _consecutive_runs(
        rows, lambda r: float(r.get("avg_focus", 0) or 0) > _FOCUS_GOOD
    )
    disc_current, disc_longest = _consecutive_runs(
        rows,
        lambda r: int(r.get("alerts", 0) or 0) <= _DISCIPLINE_ALERT_TOLERANCE,
    )

    console.print(
        Panel(
            Text("LifeScope  ·  Streaks", justify="center", style="bold white"),
            border_style="bright_blue",
            padding=(0, 2),
        )
    )
    if not rows:
        console.print(Text("No tracked days yet — start the tracker to build a streak.", style="dim"))
        return

    table = Table.grid(padding=(0, 3))
    table.add_column(style="dim", min_width=24)
    table.add_column(style="bold")
    table.add_column(style="dim")
    table.add_row(
        f"🔥 Focus streak (avg > {_FOCUS_GOOD})",
        f"{focus_current} day(s)",
        f"best: {focus_longest}",
    )
    table.add_row(
        f"🛡️  Discipline streak (≤{_DISCIPLINE_ALERT_TOLERANCE} alerts)",
        f"{disc_current} day(s)",
        f"best: {disc_longest}",
    )
    console.print(table)


# ── Exporters ─────────────────────────────────────────────────────────────
def export_json(report: dict[str, Any]) -> str:
    """Serialize the report dict as pretty-printed JSON.

    Args:
        report: A dict from :func:`lifescope.analytics.queries.build_report`.

    Returns:
        A ``json.dumps`` string (indent 2). ``default=str`` guards any stray
        non-native value.
    """
    return json.dumps(report, indent=2, default=str)


def export_csv(db: Database, spec: RangeSpec) -> str:
    """Export every raw snapshot row in ``spec``'s range as CSV text.

    Args:
        db: An open database; :meth:`Database.raw_rows` is queried.
        spec: The resolved date span.

    Returns:
        CSV text (header row + one row per snapshot). Empty ranges yield just
        an empty string's worth of newline from the writer.
    """
    rows = db.raw_rows(*spec.as_params())
    buffer = io.StringIO()
    if not rows:
        return buffer.getvalue()
    fieldnames = list(rows[0].keys())
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()
