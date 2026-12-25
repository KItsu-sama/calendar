"""Quota allocation, conflict analysis, and feasibility for v2 calendars."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .domain import (
    ActivityType,
    DueEvent,
    FlexibleActivity,
    QuotaPeriod,
)
from .resolver import Interval
from .time_utils import (
    overlapping_pairs,
    subtract_interval_blocks,
    time_window,
)

@dataclass
class Feasibility:
    feasible: bool
    required_minutes: int
    available_minutes: int
    deficit_minutes: int
    reasons: list[str]

    def to_dict(self) -> dict:
        return {
            "feasible": self.feasible,
            "required_minutes": self.required_minutes,
            "available_minutes": self.available_minutes,
            "deficit_minutes": self.deficit_minutes,
            "reasons": list(self.reasons),
        }

def _day_window(day: date, start: str, end: str) -> tuple[datetime, datetime]:
    return time_window(day, start, end)

def _available_windows(
    activity: FlexibleActivity, start: date, end: date
) -> list[tuple[datetime, datetime]]:
    windows: list[tuple[datetime, datetime]] = []
    day = start
    while day <= end:
        allowed = activity.availability.allowed_windows
        if allowed:
            for item in allowed:
                windows.append(_day_window(day, item.start_time, item.end_time))
        else:
            windows.append(
                (
                    datetime.combine(day, datetime.min.time()),
                    datetime.combine(day + timedelta(days=1), datetime.min.time()),
                )
            )
        day += timedelta(days=1)
    return windows

def allocate_flexible(
    activities: list[FlexibleActivity],
    fixed_schedule: list[Interval],
    start: date,
    end: date,
) -> tuple[list[Interval], Feasibility]:
    """Allocate required quotas without overlapping fixed commitments."""
    sessions: list[Interval] = []
    required_minutes = 0
    available_minutes = 0
    deficit = 0
    reasons: list[str] = []

    for activity in activities:
        quota = activity.quota
        required = quota.min if activity.required else 0
        required_minutes += required
        remaining = required if activity.required else quota.max
        free = subtract_interval_blocks(
            _available_windows(activity, start, end),
            fixed_schedule,
        )
        available_minutes += sum(
            int((block_end - block_start).total_seconds() // 60)
            for block_start, block_end in free
        )

        for block_start, block_end in free:
            cursor = block_start
            while cursor < block_end and remaining > 0:
                duration = int((block_end - cursor).total_seconds() // 60)
                session = min(
                    remaining,
                    quota.max,
                    activity.session.max,
                    duration,
                )
                if session < activity.session.min:
                    break
                sessions.append(
                    Interval(
                        start=cursor,
                        end=cursor + timedelta(minutes=session),
                        activity_id=activity.id,
                        name=activity.name,
                        source_date=cursor.date().isoformat(),
                    )
                )
                remaining -= session
                cursor += timedelta(minutes=session)

        if remaining:
            deficit += remaining
            reasons.append(
                f"{activity.id}: quota deficit {remaining} minutes"
            )

    return sessions, Feasibility(
        feasible=deficit == 0,
        required_minutes=required_minutes,
        available_minutes=available_minutes,
        deficit_minutes=deficit,
        reasons=reasons,
    )

def fixed_conflicts(schedule: list[Interval]) -> list[dict]:
    conflicts: list[dict] = []
    for left, right in overlapping_pairs(schedule):
        conflicts.append(
            {
                "category": "fixed_conflict",
                "left": left.to_dict(),
                "right": right.to_dict(),
            }
        )
    return conflicts

def due_event_feasibility(
    event: DueEvent,
    children: list[FlexibleActivity],
    fixed_schedule: list[Interval],
) -> Feasibility:
    start = date.fromisoformat(event.start_date)
    end = date.fromisoformat(event.due_date)
    sessions, result = allocate_flexible(
        children,
        fixed_schedule,
        start,
        end,
    )
    return result
