"""Aggregate the SQLite DAO into a single, JSON-serializable report dict.

:func:`build_report` is a *pure* function of the :class:`~lifescope.storage.Database`
read-path and a resolved :class:`~lifescope.analytics.ranges.RangeSpec`. It performs
no rendering and returns only JSON-native values (``int``/``float``/``str``/``None``/
``list``/``dict``) so that ``json.dumps(report)`` works without a custom encoder.

The shape produced here is the contract consumed by
:mod:`lifescope.analytics.report`; the two modules are written together and must
agree on every key.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from lifescope.analytics.ranges import RangeSpec
from lifescope.models import Category, Dopamine
from lifescope.storage import Database

# ── Tunables (no magic numbers in the body) ──────────────────────────────────
_MINUTES_PER_HOUR = 60
_PERCENT = 100.0
_ROUND_PCT = 1  # decimal places for percentages
_TOP_ACTIVITIES_LIMIT = 10
_APP_LIMIT = 15
_OFFENDER_LIMIT = 10
# How many recent snapshots the dashboard timeline shows.
_TIMELINE_LIMIT = 200
# How many individual captures the drill-down ("evidence" behind one activity or
# app) returns at most.
_CAPTURES_LIMIT = 100

# A "late night" snapshot is one captured at/after this hour (local clock).
_LATE_NIGHT_HOUR = 23
# Morning / afternoon split used for the insight comparison.
_MORNING_HOURS = range(0, 12)
_AFTERNOON_HOURS = range(12, 24)
# How many hours qualify as "peak" / "worst" in the insights block.
_PEAK_HOURS = 3
# Upper bound on the morning-vs-afternoon delta so a near-zero denominator does
# not produce an absurd "900% more focused" headline.
_MAX_FOCUS_DELTA_PCT = 100.0
# Categories that count as productive low-dopamine effort for discipline scoring.
_DISCIPLINE_CATEGORIES = (Category.DEEP_WORK.value, Category.LEARNING.value)

_WEEKDAY_FMT = "%a"  # "Mon"


def fmt_minutes(total_minutes: int) -> str:
    """Render a minute count as a compact ``"22h 10m"`` string.

    Args:
        total_minutes: Whole minutes (negatives are clamped to zero).

    Returns:
        ``"{H}h {MM}m"`` — e.g. ``130`` -> ``"2h 10m"``, ``45`` -> ``"0h 45m"``.
    """
    minutes = max(0, int(total_minutes))
    hours, mins = divmod(minutes, _MINUTES_PER_HOUR)
    return f"{hours}h {mins:02d}m"


def _pct(part: float, whole: float) -> float:
    """Percentage of ``part`` within ``whole``, rounded, ``0.0`` when ``whole`` is 0."""
    if whole <= 0:
        return 0.0
    return round((part / whole) * _PERCENT, _ROUND_PCT)


def _round_focus(value: Any) -> int:
    """Coerce an averaged focus score to a clean ``0..100`` integer."""
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return 0


def _hour_label(hour: int) -> str:
    """Render an integer hour as a 12-hour clock label, e.g. ``14`` -> ``"2 PM"``."""
    suffix = "AM" if hour < 12 else "PM"
    base = hour % 12
    display = 12 if base == 0 else base
    return f"{display} {suffix}"


def _hour_window(start_hour: int, end_hour: int) -> str:
    """Render an inclusive-start, exclusive-end hour window, e.g. ``"2 PM – 4 PM"``."""
    return f"{_hour_label(start_hour)} – {_hour_label(end_hour % 24)}"


def _weekday(iso_date: str) -> str:
    """Weekday abbreviation for a ``YYYY-MM-DD`` string (best-effort)."""
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime(_WEEKDAY_FMT)
    except (TypeError, ValueError):
        return ""


# ── Section builders ─────────────────────────────────────────────────────────
def _build_meta(spec: RangeSpec) -> dict[str, Any]:
    start, end = spec.as_params()
    return {"label": spec.label, "start": start, "end": end, "kind": spec.kind}


def _build_overview(totals: dict[str, Any]) -> dict[str, Any]:
    total_minutes = int(totals.get("total_minutes", 0) or 0)
    return {
        "total_minutes": total_minutes,
        "hours_str": fmt_minutes(total_minutes),
        "screenshots": int(totals.get("screenshots", 0) or 0),
        "monitors": int(totals.get("monitors", 0) or 0),
        "avg_focus": _round_focus(totals.get("avg_focus", 0)),
        "sessions": int(totals.get("sessions", 0) or 0),
    }


def _build_time_breakdown(
    rows: list[dict[str, Any]], total_minutes: int
) -> list[dict[str, Any]]:
    breakdown: list[dict[str, Any]] = []
    for row in rows:
        minutes = int(row.get("total_minutes", 0) or 0)
        breakdown.append(
            {
                "category": str(row.get("category", "unknown")),
                "minutes": minutes,
                "hours_str": fmt_minutes(minutes),
                "pct": _pct(minutes, total_minutes),
                "cnt": int(row.get("cnt", 0) or 0),
            }
        )
    return breakdown


def _build_dopamine(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_level = {str(r.get("dopamine_level")): r for r in rows}
    total_cnt = sum(int(r.get("cnt", 0) or 0) for r in rows)
    out: list[dict[str, Any]] = []
    # Stable ordering low -> medium -> high regardless of DB grouping order.
    for level in (Dopamine.LOW, Dopamine.MEDIUM, Dopamine.HIGH):
        row = by_level.get(level.value, {})
        cnt = int(row.get("cnt", 0) or 0)
        out.append(
            {
                "level": level.value,
                "cnt": cnt,
                "minutes": int(row.get("total_minutes", 0) or 0),
                "pct": _pct(cnt, total_cnt),
            }
        )
    return out


def _build_daily_focus(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        iso = str(row.get("date", ""))
        out.append(
            {
                "date": iso,
                "weekday": _weekday(iso),
                "avg_focus": _round_focus(row.get("avg_focus", 0)),
                "alerts": int(row.get("alerts", 0) or 0),
                "cnt": int(row.get("cnt", 0) or 0),
            }
        )
    return out


def _build_hourly_focus(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        out.append(
            {
                "hour": int(row.get("hour", 0) or 0),
                "avg_focus": _round_focus(row.get("avg_focus", 0)),
                "minutes": int(row.get("total_minutes", 0) or 0),
            }
        )
    return out


def _build_top_activities(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        minutes = int(row.get("total_minutes", 0) or 0)
        out.append(
            {
                "activity": str(row.get("activity", "unknown")),
                "minutes": minutes,
                "hours_str": fmt_minutes(minutes),
                "avg_focus": _round_focus(row.get("avg_focus", 0)),
                "cnt": int(row.get("cnt", 0) or 0),
            }
        )
    return out


def _build_apps(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        minutes = int(row.get("total_minutes", 0) or 0)
        out.append(
            {
                "app_name": str(row.get("app_name", "unknown")),
                "minutes": minutes,
                "hours_str": fmt_minutes(minutes),
                "avg_focus": _round_focus(row.get("avg_focus", 0)),
                "cnt": int(row.get("cnt", 0) or 0),
            }
        )
    return out


def _clock(iso_ts: str) -> str:
    """Render a stored timestamp as a short ``"2:10 PM"`` clock label."""
    try:
        dt = datetime.fromisoformat(iso_ts)
    except (TypeError, ValueError):
        return ""
    hour = dt.hour
    suffix = "AM" if hour < 12 else "PM"
    base = hour % 12
    display = 12 if base == 0 else base
    return f"{display}:{dt.minute:02d} {suffix}"


def _build_timeline(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-snapshot chronological entries — the auditable capture history.

    Each entry is what the model actually reported for one capture: when, what,
    which app, the category/focus, and a one-line detail. This is the view that
    makes a wrong reading (or a string of identical ones) obvious at a glance,
    where aggregates would hide it.
    """
    out: list[dict[str, Any]] = []
    for row in rows:
        ts = str(row.get("timestamp", ""))
        out.append(
            {
                "timestamp": ts,
                "clock": _clock(ts),
                "activity": str(row.get("activity") or "—"),
                "category": str(row.get("category", "unknown")),
                "dopamine_level": str(row.get("dopamine_level", "")),
                "focus_score": _round_focus(row.get("focus_score", 0)),
                "app_name": str(row.get("app_name") or "—"),
                "details": str(row.get("details") or ""),
                "alert": bool(int(row.get("discipline_alert", 0) or 0)),
                "minutes": int(row.get("interval_minutes", 0) or 0),
            }
        )
    return out


def _peak_alert_window(alert_hours: list[dict[str, Any]]) -> str | None:
    """Most alert-heavy hour expressed as a one-hour window, or ``None``."""
    if not alert_hours:
        return None
    # alert_hours arrives ordered by alert_count DESC; take the top hour.
    top = max(alert_hours, key=lambda r: int(r.get("alert_count", 0) or 0))
    hour = int(top.get("hour", 0) or 0)
    return _hour_window(hour, hour + _PEAK_HOURS)


def _build_alerts(
    offenders: list[dict[str, Any]], alert_hours: list[dict[str, Any]]
) -> dict[str, Any]:
    total = sum(int(r.get("alert_count", 0) or 0) for r in offenders)
    offender_list = [
        {
            "app": str(r.get("app_name", "unknown")),
            "count": int(r.get("alert_count", 0) or 0),
            "pct": _pct(int(r.get("alert_count", 0) or 0), total),
        }
        for r in offenders
    ]
    return {
        "total": total,
        "offenders": offender_list,
        "peak_window": _peak_alert_window(alert_hours),
    }


def _build_health(
    sessions: list[dict[str, Any]],
    daily_focus: list[dict[str, Any]],
    hourly_focus: list[dict[str, Any]],
    raw_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Derive coarse session-health metrics from available data.

    Snapshot intervals are time-weighted; precise break detection is not possible
    from aggregates alone, so metrics that cannot be derived are returned as
    ``None`` with a stable key rather than fabricated.
    """
    n_days = len({r.get("date") for r in daily_focus}) or 0
    n_sessions = len(sessions)
    sessions_per_day = round(n_sessions / n_days, _ROUND_PCT) if n_days else None

    # Average session length from started_at / ended_at where both are present.
    durations: list[float] = []
    for sess in sessions:
        started, ended = sess.get("started_at"), sess.get("ended_at")
        if started and ended:
            try:
                d0 = datetime.fromisoformat(str(started))
                d1 = datetime.fromisoformat(str(ended))
                minutes = (d1 - d0).total_seconds() / 60.0
                if minutes > 0:
                    durations.append(minutes)
            except ValueError:
                continue
    avg_session_len = (
        int(round(sum(durations) / len(durations))) if durations else None
    )

    # Late-night snapshots: any valid row whose hour is >= the late-night cutoff.
    late_night_count = sum(
        1
        for r in raw_rows
        if not int(r.get("parse_error", 0) or 0)
        and int(r.get("hour", 0) or 0) >= _LATE_NIGHT_HOUR
    )

    # Longest stretch (minutes) of consecutive non-break snapshots, time-weighted.
    longest_stretch = _longest_no_break_minutes(raw_rows)

    return {
        "sessions_per_day": sessions_per_day,
        "avg_session_len": avg_session_len,
        "avg_session_len_str": fmt_minutes(avg_session_len)
        if avg_session_len is not None
        else None,
        "late_night_count": late_night_count,
        "longest_stretch": longest_stretch,
        "longest_stretch_str": fmt_minutes(longest_stretch)
        if longest_stretch is not None
        else None,
    }


def _longest_no_break_minutes(raw_rows: list[dict[str, Any]]) -> int | None:
    """Longest run of consecutive non-``break`` snapshots, summed by interval.

    Rows are ordered by timestamp (as returned by ``raw_rows``). A ``break``
    category snapshot resets the running stretch.
    """
    if not raw_rows:
        return None
    best = 0
    current = 0
    for row in raw_rows:
        if int(row.get("parse_error", 0) or 0):
            continue
        interval = int(row.get("interval_minutes", 0) or 0)
        if str(row.get("category")) == Category.BREAK.value:
            current = 0
            continue
        current += interval
        best = max(best, current)
    return best


def _build_insights(hourly_focus: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive focus patterns from the per-hour averages."""
    if not hourly_focus:
        return {
            "peak_focus_hours": None,
            "worst_hours": None,
            "morning_vs_afternoon": None,
        }

    ranked = sorted(hourly_focus, key=lambda r: r["avg_focus"], reverse=True)
    peak = ranked[: _PEAK_HOURS]
    worst = ranked[-_PEAK_HOURS:]

    def _window(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not rows:
            return None
        hours = sorted(r["hour"] for r in rows)
        avg = int(round(sum(r["avg_focus"] for r in rows) / len(rows)))
        return {
            "window": _hour_window(hours[0], hours[-1] + 1),
            "avg_focus": avg,
            "hours": hours,
        }

    morning = [r for r in hourly_focus if r["hour"] in _MORNING_HOURS]
    afternoon = [r for r in hourly_focus if r["hour"] in _AFTERNOON_HOURS]
    morning_avg = (
        sum(r["avg_focus"] for r in morning) / len(morning) if morning else 0.0
    )
    afternoon_avg = (
        sum(r["avg_focus"] for r in afternoon) / len(afternoon) if afternoon else 0.0
    )

    delta_pct = _pct(morning_avg - afternoon_avg, afternoon_avg) if afternoon_avg > 0 else 0.0
    # Bound the headline so a tiny denominator can't yield e.g. "900% more".
    delta_pct = max(-_MAX_FOCUS_DELTA_PCT, min(_MAX_FOCUS_DELTA_PCT, delta_pct))
    direction = "mornings" if morning_avg >= afternoon_avg else "afternoons"

    return {
        "peak_focus_hours": _window(peak),
        "worst_hours": _window(worst),
        "morning_vs_afternoon": {
            "morning_avg": int(round(morning_avg)),
            "afternoon_avg": int(round(afternoon_avg)),
            "delta_pct": abs(delta_pct),
            "more_focused": direction,
        },
    }


def _discipline_score(
    time_breakdown: list[dict[str, Any]], total_minutes: int
) -> int:
    """Percent of tracked minutes spent in low-dopamine productive categories.

    Defined as ``deep_work + learning`` minutes over total tracked minutes,
    expressed as a ``0..100`` integer. Returns ``0`` when nothing is tracked.
    """
    if total_minutes <= 0:
        return 0
    productive = sum(
        row["minutes"]
        for row in time_breakdown
        if row["category"] in _DISCIPLINE_CATEGORIES
    )
    return int(round((productive / total_minutes) * _PERCENT))


def build_report(db: Database, spec: RangeSpec) -> dict[str, Any]:
    """Compute the full, JSON-serializable productivity report for ``spec``.

    Args:
        db: An open :class:`~lifescope.storage.Database` (read path only here).
        spec: The resolved date span to report on.

    Returns:
        A nested ``dict`` whose every leaf is JSON-native. Top-level keys:
        ``meta, overview, time_breakdown, dopamine, daily_focus, hourly_focus,
        top_activities, apps, alerts, health, insights, timeline,
        dropped_frames, discipline_score``.
    """
    start, end = spec.as_params()

    totals = db.overview_totals(start, end)
    overview = _build_overview(totals)
    total_minutes = overview["total_minutes"]

    time_breakdown = _build_time_breakdown(
        db.category_breakdown(start, end), total_minutes
    )
    hourly_focus = _build_hourly_focus(db.hourly_focus(start, end))

    return {
        "meta": _build_meta(spec),
        "overview": overview,
        "time_breakdown": time_breakdown,
        "dopamine": _build_dopamine(db.dopamine_breakdown(start, end)),
        "daily_focus": _build_daily_focus(db.daily_focus(start, end)),
        "hourly_focus": hourly_focus,
        "top_activities": _build_top_activities(
            db.top_activities(start, end, _TOP_ACTIVITIES_LIMIT)
        ),
        "apps": _build_apps(db.app_usage(start, end, _APP_LIMIT)),
        "alerts": _build_alerts(
            db.alert_offenders(start, end, _OFFENDER_LIMIT),
            db.alert_hours(start, end),
        ),
        "health": _build_health(
            db.sessions_in_range(start, end),
            db.daily_focus(start, end),
            hourly_focus,
            db.raw_rows(start, end),
        ),
        "insights": _build_insights(hourly_focus),
        "timeline": _build_timeline(db.timeline_rows(start, end, _TIMELINE_LIMIT)),
        "dropped_frames": db.parse_error_count(start, end),
        "discipline_score": _discipline_score(time_breakdown, total_minutes),
    }


def _short_day(iso_ts: str) -> str:
    """Render a stored timestamp as a short ``"Mon 16"`` day label."""
    try:
        dt = datetime.fromisoformat(iso_ts)
    except (TypeError, ValueError):
        return ""
    return dt.strftime("%a %d")


def _coerce_tags(raw: Any) -> list[str]:
    """Parse the stored JSON tags string into a list (best-effort)."""
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(t) for t in raw]
    try:
        import json

        parsed = json.loads(str(raw))
        return [str(t) for t in parsed] if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def _build_capture(row: dict[str, Any]) -> dict[str, Any]:
    """One drill-down capture: full text + a web path to its saved screenshot.

    Unlike the timeline (which clips for density) this keeps the *complete*
    activity and details strings, and turns the stored ``screenshot_path`` into a
    ``/media/...`` URL the dashboard can load — the actual visual evidence behind
    an aggregated row. ``image_url`` is ``None`` when the frame wasn't saved.
    """
    ts = str(row.get("timestamp", ""))
    shot = row.get("screenshot_path")
    image_url: str | None = None
    if shot:
        # screenshot_path is stored relative to DATA_DIR; serve it under /media/.
        rel = str(shot).replace("\\", "/").lstrip("/")
        image_url = f"/media/{rel}"
    return {
        "timestamp": ts,
        "clock": _clock(ts),
        "day": _short_day(ts),
        "activity": str(row.get("activity") or "—"),
        "category": str(row.get("category", "unknown")),
        "dopamine_level": str(row.get("dopamine_level", "")),
        "focus_score": _round_focus(row.get("focus_score", 0)),
        "app_name": str(row.get("app_name") or "—"),
        "details": str(row.get("details") or ""),
        "alert": bool(int(row.get("discipline_alert", 0) or 0)),
        "minutes": int(row.get("interval_minutes", 0) or 0),
        "monitor_index": int(row.get("monitor_index", 0) or 0),
        "tags": _coerce_tags(row.get("tags")),
        "image_url": image_url,
    }


def build_captures(
    db: Database,
    spec: RangeSpec,
    *,
    activity: str | None = None,
    app_name: str | None = None,
) -> dict[str, Any]:
    """The captures behind one aggregated activity/app row, plus a time summary.

    This powers the dashboard drill-down: click a "Top activity" or "App" row and
    see the individual snapshots that were summed into it — full text and the real
    screenshots — together with an explicit explanation of how the minutes were
    estimated (count × per-capture interval). Returns JSON-native values only.
    """
    start, end = spec.as_params()
    rows = db.captures_for(
        start, end, activity=activity, app_name=app_name, limit=_CAPTURES_LIMIT
    )
    captures = [_build_capture(r) for r in rows]

    total_minutes = sum(c["minutes"] for c in captures)
    intervals = {c["minutes"] for c in captures if c["minutes"] > 0}
    # When every capture used the same fixed cadence we can state the estimate
    # precisely; otherwise we report the average so the headline stays honest.
    if len(intervals) == 1:
        per_capture = next(iter(intervals))
        estimation = (
            f"{len(captures)} capture(s) × {per_capture} min each "
            f"≈ {fmt_minutes(total_minutes)}. Each snapshot counts for the "
            f"{per_capture}-minute gap until the next one."
        )
    elif captures:
        avg = round(total_minutes / len(captures), 1)
        estimation = (
            f"{len(captures)} capture(s), ~{avg} min each "
            f"≈ {fmt_minutes(total_minutes)} (interval varied over this range)."
        )
    else:
        estimation = "No captures recorded for this item in the selected range."

    return {
        "label": activity if activity is not None else (app_name or ""),
        "kind": "activity" if activity is not None else "app",
        "count": len(captures),
        "total_minutes": total_minutes,
        "hours_str": fmt_minutes(total_minutes),
        "estimation": estimation,
        "captures": captures,
    }
