"""Timezone-aware restaurant operating-hours parser and availability evaluator."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

IST_TZ_NAME = "Asia/Kolkata"
try:
    IST = ZoneInfo(IST_TZ_NAME)
except ZoneInfoNotFoundError:
    # IST has no daylight saving time (fixed UTC+05:30).
    IST = timezone(timedelta(hours=5, minutes=30), name=IST_TZ_NAME)  # type: ignore[assignment]

_OPEN_HOURS_RE = re.compile(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})$")

AvailabilityStatus = Literal["open", "closed_explicit", "outside_hours", "unknown_hours"]


@dataclass(frozen=True)
class AvailabilityEvaluation:
    status: AvailabilityStatus
    is_open_flag: bool
    is_within_open_hours: bool | None
    is_orderable: bool
    timezone: str
    clock_enforced: bool
    evaluated_at: datetime
    reason: str | None


def parse_open_hours(open_hours: str | None) -> tuple[int, int] | None:
    """Parse HH:MM-HH:MM into (open_minutes_since_midnight, close_minutes_since_midnight).

    Returns None when missing or malformed. Allows 00:00..23:59 for both endpoints.
    """
    if not open_hours or not isinstance(open_hours, str):
        return None
    match = _OPEN_HOURS_RE.match(open_hours.strip())
    if not match:
        return None
    sh, sm, eh, em = (int(g) for g in match.groups())
    if not (0 <= sh <= 23 and 0 <= sm <= 59 and 0 <= eh <= 23 and 0 <= em <= 59):
        return None
    return sh * 60 + sm, eh * 60 + em


def evaluate_availability(
    *,
    is_open_flag: bool,
    open_hours: str | None,
    clock_enforced: bool,
    at_time: datetime | None = None,
) -> AvailabilityEvaluation:
    """Evaluate restaurant availability in Asia/Kolkata with overnight wrap-around support.

    Rules (approved Stage 5 decisions):
    - is_open_flag == False -> closed_explicit, ALWAYS non-orderable.
    - Missing/invalid open_hours -> unknown_hours; orderable ONLY when clock_enforced=False.
    - Outside open_hours -> outside_hours; orderable ONLY when clock_enforced=False.
    - Within open_hours -> open, orderable=True.
    """
    if at_time is None:
        now_ist = datetime.now(IST)
    else:
        if at_time.tzinfo is None or at_time.utcoffset() is None:
            raise ValueError("at_time must be timezone-aware (tzinfo and utcoffset must not be None).")
        now_ist = at_time.astimezone(IST)

    if not is_open_flag:
        parsed = parse_open_hours(open_hours)
        within: bool | None = None
        if parsed is not None:
            within = _is_minute_in_window(now_ist.hour * 60 + now_ist.minute, parsed[0], parsed[1])
        return AvailabilityEvaluation(
            status="closed_explicit",
            is_open_flag=False,
            is_within_open_hours=within,
            is_orderable=False,
            timezone=IST_TZ_NAME,
            clock_enforced=clock_enforced,
            evaluated_at=now_ist,
            reason="Restaurant is explicitly marked closed.",
        )

    parsed = parse_open_hours(open_hours)
    if parsed is None:
        return AvailabilityEvaluation(
            status="unknown_hours",
            is_open_flag=True,
            is_within_open_hours=None,
            is_orderable=not clock_enforced,
            timezone=IST_TZ_NAME,
            clock_enforced=clock_enforced,
            evaluated_at=now_ist,
            reason="Operating hours are missing or invalid.",
        )

    now_min = now_ist.hour * 60 + now_ist.minute
    within_hours = _is_minute_in_window(now_min, parsed[0], parsed[1])
    if within_hours:
        return AvailabilityEvaluation(
            status="open",
            is_open_flag=True,
            is_within_open_hours=True,
            is_orderable=True,
            timezone=IST_TZ_NAME,
            clock_enforced=clock_enforced,
            evaluated_at=now_ist,
            reason=None,
        )

    return AvailabilityEvaluation(
        status="outside_hours",
        is_open_flag=True,
        is_within_open_hours=False,
        is_orderable=not clock_enforced,
        timezone=IST_TZ_NAME,
        clock_enforced=clock_enforced,
        evaluated_at=now_ist,
        reason="Restaurant is currently outside its scheduled operating hours in Asia/Kolkata.",
    )


def _is_minute_in_window(now_min: int, open_min: int, close_min: int) -> bool:
    """Check whether now_min falls within [open_min, close_min), supporting overnight windows."""
    if open_min == close_min:
        return True
    if open_min < close_min:
        return open_min <= now_min < close_min
    # Overnight schedule (e.g., 18:00-02:00)
    return now_min >= open_min or now_min < close_min
