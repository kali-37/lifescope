"""Resolve CLI date selectors into a concrete, inclusive ``[start, end]`` span.

Exactly one selector group is honoured, in priority order: explicit
``start``+``end`` range > ``--date`` > ``--week`` > ``--month`` > default (today).
``today`` is injectable so the logic is deterministically testable.
"""

from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_YM_RE = re.compile(r"^\d{4}-\d{1,2}$")
_MONTHS_FULL = [
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
]
_MONTHS_ABBR = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


@dataclass(frozen=True, slots=True)
class RangeSpec:
    """A resolved date span plus a human label and its kind."""

    start: date
    end: date
    label: str
    kind: str  # "day" | "week" | "month" | "range"

    def as_params(self) -> tuple[str, str]:
        """The ``(start, end)`` ISO strings used in DAO queries."""
        return self.start.isoformat(), self.end.isoformat()


class DateParseError(ValueError):
    """Raised when a user-supplied date selector cannot be parsed."""


def _parse_single_date(value: str, today: date) -> date:
    text = value.strip()
    if text.lower() == "today":
        return today
    if text.lower() == "yesterday":
        return today - timedelta(days=1)
    if _ISO_RE.match(text):
        return datetime.strptime(text, "%Y-%m-%d").date()
    # "June 14" / "Jun 14" — interpreted in the current year. The year is pinned
    # into the parse input (rather than relying on strptime's ambiguous default
    # year, which is deprecated as of Python 3.14) so leap days parse correctly.
    for fmt in ("%B %d", "%b %d"):
        try:
            parsed = datetime.strptime(f"{text} {today.year}", f"{fmt} %Y")
            return parsed.date()
        except ValueError:
            continue
    raise DateParseError(f"Could not parse date: {value!r}")


def _month_to_number(value: str) -> int:
    key = value.strip().lower()
    if key in _MONTHS_FULL:
        return _MONTHS_FULL.index(key) + 1
    if key in _MONTHS_ABBR:
        return _MONTHS_ABBR.index(key) + 1
    raise DateParseError(f"Unknown month: {value!r}")


def _fmt_day(d: date) -> str:
    return d.strftime("%b %-d") if hasattr(d, "strftime") else str(d)


def _human_day(d: date) -> str:
    return d.strftime("%a · %b %-d, %Y")


def _human_span(start: date, end: date) -> str:
    if start.year == end.year:
        return f"{start.strftime('%b %-d')} – {end.strftime('%b %-d, %Y')}"
    return f"{start.strftime('%b %-d, %Y')} – {end.strftime('%b %-d, %Y')}"


def resolve_range(
    *,
    date: str | None = None,  # noqa: A002 — mirrors the CLI flag name
    week: int | None = None,
    month: str | None = None,
    start: str | None = None,
    end: str | None = None,
    today: date | None = None,
) -> RangeSpec:
    """Resolve the active selector into a :class:`RangeSpec`."""
    from datetime import date as _date

    today = today or _date.today()

    if start and end:
        s = _parse_single_date(start, today)
        e = _parse_single_date(end, today)
        if e < s:
            s, e = e, s
        return RangeSpec(s, e, f"{_human_span(s, e)}", "range")

    if date is not None:
        d = _parse_single_date(date, today)
        return RangeSpec(d, d, _human_day(d), "day")

    if week is not None:
        offset = int(week)
        week_start = today - timedelta(days=today.weekday()) - timedelta(weeks=offset)
        week_end = week_start + timedelta(days=6)
        return RangeSpec(week_start, week_end, f"Week of {_human_span(week_start, week_end)}", "week")

    if month is not None:
        text = month.strip()
        if _YM_RE.match(text):
            year, mon = (int(x) for x in text.split("-"))
        else:
            year, mon = today.year, _month_to_number(text)
        last = monthrange(year, mon)[1]
        s, e = _date(year, mon, 1), _date(year, mon, last)
        return RangeSpec(s, e, s.strftime("%B %Y"), "month")

    return RangeSpec(today, today, _human_day(today), "day")
