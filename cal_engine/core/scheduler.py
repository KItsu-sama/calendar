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
from .v2_resolver import Interval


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


def _minutes(value: str) -> int:
    hour, minute = map(int, value.split(":"))
    return hour * 60 + minute


def _day_window(day: date, start: str, end: str) -> tuple[datetime, datetime]:
    start_hour, start_minute = divmod(_minutes(start), 60)
    end_hour, end_minute = divmod(_minutes(end), 60)
    start_dt = datetime.combine(
        day, datetime.min.time().replace(hour=start_hour, minute=start_minute)
    )
    end_dt = datetime.combine(
        day, datetime.min.time().replace(hour=end_hour, minute=end_minute)
    )
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    return start_dt, end_dt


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


def _subtract(blocks: list[tuple[datetime, datetime]], busy: list[Interval]):
    free: list[tuple[datetime, datetime]] = []
    for block_start, block_end in blocks:
        cursor = block_start
        for interval in sorted(busy, key=lambda item: item.start):
            if interval.end <= cursor or interval.start >= block_end:
                continue
            if interval.start > cursor:
                free.append((cursor, min(interval.start, block_end)))
            cursor = max(cursor, interval.end)
        if cursor < block_end:
            free.append((cursor, block_end))
    return free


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
    reasons: list[str] = []

    for activity in activities:
        quota = activity.quota
        required = quota.min if activity.required else 0
        required_minutes += required
        remaining = required if activity.required else quota.max
        free = _subtract(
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
            reasons.append(
                f"{activity.id}: quota deficit {remaining} minutes"
            )

    deficit = sum(
        int(reason.rsplit(" ", 2)[-2])
        for reason in reasons
        if reason.endswith("minutes")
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
    ordered = sorted(schedule, key=lambda item: item.start)
    for index, left in enumerate(ordered):
        for right in ordered[index + 1 :]:
            if right.start >= left.end:
                break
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
