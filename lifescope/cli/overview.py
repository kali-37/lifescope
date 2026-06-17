"""``lifescope overview`` — render productivity reports from stored snapshots.

Thin orchestration layer: resolve the date selector to a
:class:`~lifescope.analytics.ranges.RangeSpec`, build the report dict, then
render or export it. All heavy lifting lives in :mod:`lifescope.analytics`.
"""

from __future__ import annotations

import click
from rich.console import Console

from lifescope.analytics.queries import build_report
from lifescope.analytics.ranges import DateParseError, resolve_range
from lifescope.analytics.report import (
    SECTIONS,
    export_csv,
    export_json,
    render_report,
    render_streaks,
)
from lifescope.app import build_database

_EXPORT_JSON = "json"
_EXPORT_CSV = "csv"


@click.command(name="overview")
@click.option(
    "--date",
    "date_",
    default=None,
    help="Date: 'today', 'yesterday', 'June 14', or 'YYYY-MM-DD'.",
)
@click.option(
    "--week",
    default=None,
    is_flag=False,
    flag_value=0,
    type=int,
    help="Week offset (0 = current Mon–Sun, 1 = last week, …).",
)
@click.option("--month", default=None, help="Month name (e.g. 'june') or 'YYYY-MM'.")
@click.option("--start", default=None, help="Custom range start (YYYY-MM-DD).")
@click.option("--end", default=None, help="Custom range end (YYYY-MM-DD).")
@click.option(
    "--section",
    default=None,
    type=click.Choice(SECTIONS),
    help="Render only one section of the report.",
)
@click.option(
    "--export",
    "export",
    default=None,
    type=click.Choice([_EXPORT_JSON, _EXPORT_CSV]),
    help="Export the report instead of rendering it.",
)
@click.option("--streaks", is_flag=True, help="Show focus & discipline streaks.")
def overview(
    date_: str | None,
    week: int | None,
    month: str | None,
    start: str | None,
    end: str | None,
    section: str | None,
    export: str | None,
    streaks: bool,
) -> None:
    """Query and display productivity intelligence from the terminal."""
    console = Console()
    db = build_database()
    try:
        if streaks:
            render_streaks(console, db)
            return

        try:
            spec = resolve_range(
                date=date_, week=week, month=month, start=start, end=end
            )
        except DateParseError as exc:
            raise click.ClickException(str(exc)) from exc

        if export == _EXPORT_JSON:
            report = build_report(db, spec)
            click.echo(export_json(report))
        elif export == _EXPORT_CSV:
            click.echo(export_csv(db, spec))
        else:
            report = build_report(db, spec)
            render_report(console, report, section)
    finally:
        db.close()
