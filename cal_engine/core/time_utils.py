"""Shared datetime helpers for scheduling and parsing."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Iterator, TypeVar


IntervalT = TypeVar("IntervalT")


def next_weekday(
    from_date: date,
    target_weekday: int,
    include_from_date: bool = True,
) -> date:
    """Return the next date for a Python weekday index (Monday is 0)."""
    delta = (target_weekday - from_date.weekday()) % 7
    if delta == 0 and not include_from_date:
        delta = 7
    return from_date + timedelta(days=delta)


def time_window(day: date, start_time: str, end_time: str) -> tuple[datetime, datetime]:
    """Build a day window, extending an end-before-start range to the next day."""
    start_hour, start_minute = map(int, start_time.split(":"))
    end_hour, end_minute = map(int, end_time.split(":"))
    start = datetime.combine(
        day,
        datetime.min.time().replace(hour=start_hour, minute=start_minute),
    )
    end = datetime.combine(
        day,
        datetime.min.time().replace(hour=end_hour, minute=end_minute),
    )
    if end <= start:
        end += timedelta(days=1)
    return start, end


def overlapping_pairs(
    intervals: list[IntervalT],
) -> Iterator[tuple[IntervalT, IntervalT]]:
    """Yield strict overlapping pairs from intervals sorted by start time."""
    ordered = sorted(intervals, key=lambda item: item.start)
    for index, left in enumerate(ordered):
        for right in ordered[index + 1 :]:
            if right.start >= left.end:
                break
            if left.start < right.end and left.end > right.start:
                yield left, right


def subtract_interval_blocks(
    blocks: list[tuple[datetime, datetime]],
    busy: list[IntervalT],
) -> list[tuple[datetime, datetime]]:
    """Subtract busy intervals from each block, preserving block order."""
    free: list[tuple[datetime, datetime]] = []
    ordered_busy = sorted(busy, key=lambda item: item.start)
    for block_start, block_end in blocks:
        cursor = block_start
        for interval in ordered_busy:
            if interval.end <= cursor or interval.start >= block_end:
                continue
            if interval.start > cursor:
                free.append((cursor, min(interval.start, block_end)))
            cursor = max(cursor, interval.end)
        if cursor < block_end:
            free.append((cursor, block_end))
    return free
