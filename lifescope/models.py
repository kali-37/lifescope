"""Domain models for LifeScope.

These dataclasses are the single source of truth for the shapes that flow between
the capture layer, the vision client, and storage. Keeping them here (rather than
passing raw dicts around) is what lets every other module stay small and typed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Category(str, Enum):
    """How a moment of screen time is classified."""

    DEEP_WORK = "deep_work"
    LEARNING = "learning"
    DISTRACTION = "distraction"
    COMMUNICATION = "communication"
    BREAK = "break"

    @classmethod
    def coerce(cls, value: Any) -> Category:
        """Best-effort coercion of a model-returned string to a Category."""
        if isinstance(value, Category):
            return value
        try:
            return cls(str(value).strip().lower())
        except ValueError:
            return cls.BREAK


class Dopamine(str, Enum):
    """Relative dopamine load of the activity."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @classmethod
    def coerce(cls, value: Any) -> Dopamine:
        if isinstance(value, Dopamine):
            return value
        try:
            return cls(str(value).strip().lower())
        except ValueError:
            return cls.MEDIUM


def _clamp_score(value: Any) -> int:
    try:
        score = int(round(float(value)))
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, score))


@dataclass(frozen=True, slots=True)
class Analysis:
    """Structured result returned by the vision model for a single frame."""

    activity: str
    category: Category
    dopamine_level: Dopamine
    focus_score: int
    app_name: str
    details: str
    discipline_alert: bool
    tags: list[str] = field(default_factory=list)
    parse_error: bool = False
    raw_response: str | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any], *, raw: str | None = None) -> Analysis:
        """Build a validated Analysis from the model's JSON payload."""
        tags = data.get("tags") or []
        if not isinstance(tags, list):
            tags = [str(tags)]
        return cls(
            activity=str(data.get("activity", "unknown"))[:200],
            category=Category.coerce(data.get("category")),
            dopamine_level=Dopamine.coerce(data.get("dopamine_level")),
            focus_score=_clamp_score(data.get("focus_score")),
            app_name=str(data.get("app_name", "unknown"))[:120],
            details=str(data.get("details", ""))[:500],
            discipline_alert=bool(data.get("discipline_alert", False)),
            tags=[str(t)[:40] for t in tags][:6],
            parse_error=False,
            raw_response=raw,
        )

    @classmethod
    def parse_failure(cls, raw: str | None) -> Analysis:
        """Sentinel Analysis used when the model output could not be parsed."""
        return cls(
            activity="unparseable response",
            category=Category.BREAK,
            dopamine_level=Dopamine.MEDIUM,
            focus_score=0,
            app_name="unknown",
            details="The vision model returned a response that could not be parsed.",
            discipline_alert=False,
            tags=[],
            parse_error=True,
            raw_response=raw,
        )


@dataclass(slots=True)
class MonitorFrame:
    """A single captured monitor image, ready to send and (optionally) persisted."""

    monitor_index: int
    width: int
    height: int
    image_b64: str
    saved_path: str | None = None


@dataclass(slots=True)
class Snapshot:
    """A fully-analysed monitor frame — the unit stored in the ``snapshots`` table."""

    timestamp: datetime
    monitor_index: int
    analysis: Analysis
    session_id: str
    interval_minutes: int
    screenshot_path: str | None = None
    # True when the screen-diff idle gate skipped the vision call for a static
    # screen. The row still counts time, but its analysis is a synthetic idle
    # marker rather than a model inference.
    is_idle: bool = False

    def to_row(self) -> dict[str, Any]:
        """Flatten to a dict matching the ``snapshots`` table columns."""
        a = self.analysis
        return {
            "timestamp": self.timestamp.isoformat(sep=" ", timespec="seconds"),
            "date": self.timestamp.date().isoformat(),
            "hour": self.timestamp.hour,
            "monitor_index": self.monitor_index,
            "screenshot_path": self.screenshot_path,
            "activity": a.activity,
            "category": a.category.value,
            "dopamine_level": a.dopamine_level.value,
            "focus_score": a.focus_score,
            "app_name": a.app_name,
            "details": a.details,
            "discipline_alert": int(a.discipline_alert),
            "tags": json.dumps(a.tags),
            "interval_minutes": self.interval_minutes,
            "parse_error": int(a.parse_error),
            "is_idle": int(self.is_idle),
            "raw_response": a.raw_response,
            "session_id": self.session_id,
        }


@dataclass(slots=True)
class Session:
    """One continuous run of the tracker daemon."""

    session_id: str
    started_at: datetime
    ended_at: datetime | None = None
    total_snaps: int = 0
