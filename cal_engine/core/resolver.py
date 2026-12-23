"""Recurrence expansion and fixed schedule resolution."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterator

from .domain import (
    CalendarDocument,
    FixedActivity,
    OccurrenceAction,
    RecurrenceRule,
    RecurrenceType,
)


@dataclass
class Interval:
    start: datetime
    end: datetime
    activity_id: str
    name: str
    source_date: str

    def to_dict(self) -> dict:
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "activity_id": self.activity_id,
            "name": self.name,
            "source_date": self.source_date,
        }


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def day_code_for(value: date) -> str:
    """Return the three-letter weekday code for a date."""
    return ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"][value.weekday()]


def next_occurrence(
    from_date: date,
    day_code: str,
    include_from_date: bool = True,
) -> date:
    """Return the next date on/after from_date for a weekday code."""
    weekdays = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    target = weekdays.index(day_code)
    delta = (target - from_date.weekday()) % 7
    if delta == 0 and not include_from_date:
        delta = 7
    return from_date + timedelta(days=delta)


def _time(value: str) -> tuple[int, int]:
    hour, minute = map(int, value.split(":"))
    return hour, minute


def _interval(activity: FixedActivity, on_date: date, source_date: date) -> Interval:
    day_window = activity.day_time_windows.get(day_code_for(on_date))
    start_time = day_window.start_time if day_window else activity.start_time
    end_time = day_window.end_time if day_window else activity.end_time
    start_hour, start_minute = _time(start_time)
    end_hour, end_minute = _time(end_time)
    start = datetime.combine(
        on_date,
        datetime.min.time().replace(hour=start_hour, minute=start_minute),
    )
    end = datetime.combine(
        on_date,
        datetime.min.time().replace(hour=end_hour, minute=end_minute),
    )
    if end <= start:
        end += timedelta(days=1)
    return Interval(
        start=start,
        end=end,
        activity_id=activity.id,
        name=activity.name,
        source_date=source_date.isoformat(),
    )


def _valid_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def recurrence_dates(
    rule: RecurrenceRule,
    start: date,
    end: date,
    fallback_start: date | None = None,
) -> Iterator[date]:
    """Expand a recurrence deterministically over an inclusive date range."""
    first = _parse_date(rule.start_date) if rule.start_date else fallback_start
    if first is None:
        return
    limit = _parse_date(rule.end_date) if rule.end_date else end
    limit = min(limit, end)
    count = rule.count
    emitted = 0

    if rule.type == RecurrenceType.ONCE:
        if start <= first <= limit:
            yield first
        return

    if rule.type == RecurrenceType.DAILY:
        candidate = first
        while candidate <= limit:
            if count is not None and emitted >= count:
                return
            if candidate >= start and day_code_for(candidate) not in rule.except_days:
                yield candidate
            if day_code_for(candidate) not in rule.except_days:
                emitted += 1
            candidate += timedelta(days=1)
        return

    if rule.type == RecurrenceType.WEEKLY:
        weekdays = set(rule.weekdays)
        candidate = first
        while candidate <= limit:
            if count is not None and emitted >= count:
                return
            if not weekdays or candidate.strftime("%a").upper()[:3] in weekdays:
                if candidate >= start:
                    yield candidate
                emitted += 1
            candidate += timedelta(days=1)
        return

    if rule.type == RecurrenceType.MONTHLY:
        days = rule.month_dates or [first.day]
        candidate = date(first.year, first.month, 1)
        while candidate <= limit:
            if count is not None and emitted >= count:
                return
            for day in sorted(set(days)):
                occurrence = _valid_date(candidate.year, candidate.month, day)
                if occurrence and first <= occurrence <= limit:
                    if occurrence >= start:
                        yield occurrence
                    emitted += 1
                    if count is not None and emitted >= count:
                        return
            if candidate.month == 12:
                candidate = date(candidate.year + 1, 1, 1)
            else:
                candidate = date(candidate.year, candidate.month + 1, 1)
        return

    if rule.type == RecurrenceType.YEARLY:
        month = rule.month or first.month
        day = rule.month_day or first.day
        year = first.year
        while date(year, 1, 1) <= limit:
            if count is not None and emitted >= count:
                return
            occurrence = _valid_date(year, month, day)
            if occurrence and first <= occurrence <= limit:
                if occurrence >= start:
                    yield occurrence
                emitted += 1
            year += 1


class ScheduleResolver:
    def __init__(self, document: CalendarDocument):
        self.document = document
        self._exceptions = {
            (item.target_activity_id, item.occurrence_date): item
            for item in document.exceptions
        }

    def build_actual_schedule(self, start: date, end: date) -> list[Interval]:
        intervals: list[Interval] = []
        probe_start = start - timedelta(days=366)
        for activity in self.document.activities:
            if not isinstance(activity, FixedActivity):
                continue
            if activity.date:
                dates = [date.fromisoformat(activity.date)]
            elif activity.recurrence:
                dates = recurrence_dates(
                    activity.recurrence,
                    probe_start,
                    end,
                    probe_start,
                )
            else:
                continue
            for occurrence in dates:
                exception = self._exceptions.get((activity.id, occurrence.isoformat()))
                if exception and exception.action == OccurrenceAction.CANCEL:
                    continue
                destination = occurrence
                replacement = None
                if exception and exception.action == OccurrenceAction.MOVE:
                    if exception.replacement_date is None:
                        raise ValueError(
                            f"MOVE exception '{exception.id}' has no replacement date."
                        )
                    destination = date.fromisoformat(exception.replacement_date)
                    replacement = exception.replacement_time
                elif exception and exception.action == OccurrenceAction.CHANGE_TIME:
                    replacement = exception.replacement_time
                if not (start <= destination <= end):
                    continue
                interval = _interval(activity, destination, occurrence)
                if replacement:
                    interval.start = datetime.combine(
                        destination,
                        datetime.min.time().replace(
                            hour=int(replacement.start_time.split(":")[0]),
                            minute=int(replacement.start_time.split(":")[1]),
                        ),
                    )
                    interval.end = datetime.combine(
                        destination,
                        datetime.min.time().replace(
                            hour=int(replacement.end_time.split(":")[0]),
                            minute=int(replacement.end_time.split(":")[1]),
                        ),
                    )
                    if interval.end <= interval.start:
                        interval.end += timedelta(days=1)
                intervals.append(interval)
        return sorted(intervals, key=lambda item: (item.start, item.end, item.activity_id))

    @staticmethod
    def calculate_free_time(
        schedule: list[Interval], start: datetime, end: datetime
    ) -> list[Interval]:
        free: list[Interval] = []
        cursor = start
        for interval in sorted(schedule, key=lambda item: item.start):
            if interval.end <= cursor or interval.start >= end:
                continue
            if interval.start > cursor:
                free.append(
                    Interval(cursor, interval.start, "FREE", "Free time", cursor.date().isoformat())
                )
            cursor = max(cursor, interval.end)
        if cursor < end:
            free.append(Interval(cursor, end, "FREE", "Free time", cursor.date().isoformat()))
        return free
