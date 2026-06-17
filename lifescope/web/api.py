"""JSON API layer for the web dashboard.

These functions are the dashboard's entire backend contract. Each takes an open
:class:`~lifescope.storage.Database` (and/or :class:`~lifescope.config.Settings`)
and returns a plain, JSON-native ``dict`` — no Flask, no serializers, no ORM.
They reuse the *exact* same :func:`~lifescope.analytics.queries.build_report`
that powers the ``overview`` CLI, so the terminal report and the dashboard can
never disagree.

The HTTP layer in :mod:`lifescope.web.server` is a thin shell over these; keeping
the data-shaping here makes it unit-testable without sockets.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from lifescope.analytics.queries import build_captures, build_report
from lifescope.analytics.ranges import DateParseError, RangeSpec, resolve_range
from lifescope.config import Settings
from lifescope.runtime_status import read_status
from lifescope.storage import Database

# Range selectors the dashboard's UI exposes, mapped to resolve_range() kwargs.
# Kept here (not in the frontend) so the API owns what "this week" means.
_PRESETS = ("today", "yesterday", "week", "last_week", "month", "7d", "30d")


class ApiError(ValueError):
    """A bad client request (e.g. an unparseable range)."""


def _resolve(params: dict[str, str], *, today: date | None = None) -> RangeSpec:
    """Resolve dashboard query params into a :class:`RangeSpec`.

    Accepts either a ``preset`` (the common case the UI uses) or the same
    ``date``/``week``/``month``/``start``/``end`` selectors as the CLI.
    """
    today = today or date.today()
    preset = params.get("preset")
    try:
        if preset:
            return _resolve_preset(preset, today=today)
        return resolve_range(
            date=params.get("date"),
            week=int(params["week"]) if params.get("week") else None,
            month=params.get("month"),
            start=params.get("start"),
            end=params.get("end"),
            today=today,
        )
    except (DateParseError, ValueError) as exc:
        raise ApiError(str(exc)) from exc


def _resolve_preset(preset: str, *, today: date) -> RangeSpec:
    key = preset.strip().lower()
    if key == "today":
        return resolve_range(date="today", today=today)
    if key == "yesterday":
        return resolve_range(date="yesterday", today=today)
    if key == "week":
        return resolve_range(week=0, today=today)
    if key == "last_week":
        return resolve_range(week=1, today=today)
    if key == "month":
        return resolve_range(month=today.strftime("%Y-%m"), today=today)
    if key in {"7d", "30d"}:
        from datetime import timedelta

        span = 7 if key == "7d" else 30
        start = (today - timedelta(days=span - 1)).isoformat()
        return resolve_range(start=start, end=today.isoformat(), today=today)
    raise ApiError(f"Unknown preset: {preset!r}")


def report_payload(db: Database, params: dict[str, str]) -> dict[str, Any]:
    """The main dashboard payload: a full report plus the list of valid presets."""
    spec = _resolve(params)
    report = build_report(db, spec)
    report["presets"] = list(_PRESETS)
    return report


def captures_payload(db: Database, params: dict[str, str]) -> dict[str, Any]:
    """Drill-down payload: the individual captures behind one activity or app.

    The dashboard calls this when a "Top activity" / "App" row is clicked. The
    range is resolved exactly as for :func:`report_payload`, and ``activity`` or
    ``app`` selects which aggregated row to expand. Exactly one must be provided.
    """
    spec = _resolve(params)
    activity = params.get("activity")
    app = params.get("app")
    if activity is None and app is None:
        raise ApiError("captures requires an 'activity' or 'app' parameter")
    if activity is not None and app is not None:
        raise ApiError("captures takes only one of 'activity' or 'app'")
    return build_captures(db, spec, activity=activity, app_name=app)


def status_payload(settings: Settings) -> dict[str, Any]:
    """Live daemon heartbeat (running? paused? last capture? key rotation?)."""
    return read_status(settings.status_path)


def streaks_payload(db: Database) -> dict[str, Any]:
    """Per-day focus across the whole dataset, for the streak/heatmap strip."""
    rows = db.all_daily_focus()
    days = [
        {
            "date": str(r.get("date", "")),
            "avg_focus": _round_focus(r.get("avg_focus")),
            "alerts": int(r.get("alerts", 0) or 0),
        }
        for r in rows
    ]
    current, longest = _focus_streaks(days)
    return {"days": days, "current_streak": current, "longest_streak": longest}


def meta_payload(settings: Settings) -> dict[str, Any]:
    """Static-ish info the UI shows in its header / about section."""
    from lifescope import __version__

    return {
        "version": __version__,
        "min_interval_minutes": settings.min_interval_minutes,
        "max_interval_minutes": settings.max_interval_minutes,
        "pause_when_idle": settings.pause_when_idle,
    }


# ── small helpers ─────────────────────────────────────────────────────────────
def _round_focus(value: Any) -> int:
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return 0


# A day "counts" toward a focus streak at or above this average focus score.
_STREAK_FOCUS_THRESHOLD = 60


def _focus_streaks(days: list[dict[str, Any]]) -> tuple[int, int]:
    """(current, longest) run of consecutive days meeting the focus threshold."""
    longest = run = 0
    for day in days:
        if day["avg_focus"] >= _STREAK_FOCUS_THRESHOLD:
            run += 1
            longest = max(longest, run)
        else:
            run = 0
    # ``run`` ends as the trailing streak == current streak (days are date-sorted).
    return run, longest
