"""Schedule analysis dimensions for the v2 CLI.

Each function answers one distinct question about a calendar window:

- conflicts: what overlaps?
- feasibility: can all requirements be satisfied?
- quota: are minimum and maximum requirements satisfied?
- workload: how much work is allocated?
- availability: how much free time remains?
- balance: is the distribution reasonable?
- deadlines: what is due and when?
- violations: which hard constraints are broken?
- report: the combined picture across every dimension.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import mean, pstdev
from typing import Any

from .domain import AtEvent, DueEvent, FlexibleActivity
from .scheduler import allocate_flexible, fixed_conflicts
from .v2_resolver import Interval, ScheduleResolver


@dataclass
class _Window:
    start: date
    end: date


def _flexible_activities(document) -> list:
    return [item for item in document.activities if isinstance(item, FlexibleActivity)]


def _events(document) -> list:
    return [item for item in document.activities if isinstance(item, (DueEvent, AtEvent))]


def _schedule(document: Any, start: date, end: date) -> list[Interval]:
    return ScheduleResolver(document).build_actual_schedule(start, end)


def _occupied_minutes(schedule: list[Interval]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for item in schedule:
        totals[item.activity_id] = totals.get(item.activity_id, 0) + int(
            (item.end - item.start).total_seconds() // 60
        )
    return totals


def _daily_minutes(schedule: list[Interval]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for item in schedule:
        day = item.start.date().isoformat()
        totals[day] = totals.get(day, 0) + int((item.end - item.start).total_seconds() // 60)
    return totals


def quota_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """Are minimum and maximum requirements satisfied? (Per-flexible-activity detail.)"""
    fixed = _schedule(document, start, end)
    occupied = _occupied_minutes(fixed)
    flexible = _flexible_activities(document)
    details: list[dict[str, Any]] = []
    all_met = True
    for activity in flexible:
        required = activity.quota.min if activity.required else 0
        ceiling = activity.quota.max
        allocated = occupied.get(activity.id, 0)
        deficit = max(required - allocated, 0)
        over_ceiling = max(allocated - ceiling, 0)
        met = deficit == 0 and over_ceiling == 0
        all_met = all_met and met
        details.append(
            {
                "id": activity.id,
                "name": activity.name,
                "quota": {
                    "min": activity.quota.min,
                    "max": activity.quota.max,
                    "period": activity.quota.period.value,
                },
                "required_minutes": required,
                "allocated_minutes": allocated,
                "deficit_minutes": deficit,
                "over_ceiling_minutes": over_ceiling,
                "min_met": deficit == 0,
                "max_respected": over_ceiling == 0,
                "met": met,
            }
        )
    return {
        "all_requirements_met": all_met,
        "activities": details,
    }


def workload_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """How much work is allocated? (Per-activity and per-day minutes.)"""
    schedule = _schedule(document, start, end)
    occupied = _occupied_minutes(schedule)
    daily = _daily_minutes(schedule)
    by_activity: list[dict[str, Any]] = []
    for activity in document.activities:
        minutes = occupied.get(activity.id, 0)
        if minutes:
            by_activity.append(
                {
                    "id": activity.id,
                    "name": activity.name,
                    "type": activity.type.value,
                    "total_minutes": minutes,
                }
            )
    by_activity.sort(key=lambda item: (-item["total_minutes"], item["id"]))
    by_date = [
        {"date": day, "minutes": daily[day]} for day in sorted(daily)
    ]
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "total_minutes": sum(daily.values()),
        "by_activity": by_activity,
        "by_date": by_date,
    }


def availability_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """How much free time remains? (Usable gaps per day.)"""
    schedule = _schedule(document, start, end)
    window_start = datetime.combine(start, datetime.min.time())
    window_end = datetime.combine(end + timedelta(days=1), datetime.min.time())
    free = ScheduleResolver.calculate_free_time(schedule, window_start, window_end)
    by_date: dict[str, list[dict[str, str]]] = {}
    total_minutes = 0
    for item in free:
        day = item.start.date().isoformat()
        minutes = int((item.end - item.start).total_seconds() // 60)
        total_minutes += minutes
        by_date.setdefault(day, []).append(
            {"start": item.start.isoformat(), "end": item.end.isoformat(), "minutes": minutes}
        )
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "total_free_minutes": total_minutes,
        "by_date": [
            {"date": day, "free_minutes": sum(b["minutes"] for b in blocks), "blocks": blocks}
            for day, blocks in sorted(by_date.items())
        ],
    }


def balance_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """Is the distribution reasonable? (Daily-load and per-activity spread.)"""
    workload = workload_report(document, start, end)
    daily_minutes = [entry["minutes"] for entry in workload["by_date"]]
    activity_minutes = [entry["total_minutes"] for entry in workload["by_activity"]]

    def stats(values: list[int]) -> dict[str, float | int]:
        if not values:
            return {"count": 0, "mean": 0, "min": 0, "max": 0, "stddev": 0}
        return {
            "count": len(values),
            "mean": round(mean(values), 2),
            "min": min(values),
            "max": max(values),
            "stddev": round(pstdev(values), 2),
        }

    daily_stats = stats(daily_minutes)
    activity_stats = stats(activity_minutes)
    mean_daily = daily_stats["mean"]
    balance_score = None
    if mean_daily > 0:
        balance_score = round(max(0.0, 1.0 - daily_stats["stddev"] / mean_daily), 4)
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "daily_load": daily_stats,
        "activity_load": activity_stats,
        "balance_score": balance_score,
        "balanced": balance_score is not None and balance_score >= 0.7,
    }


def deadlines_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """What is due and when? (Event deadline status.)"""
    today = start
    items: list[dict[str, Any]] = []
    for event in _events(document):
        due = date.fromisoformat(event.due_date)
        days_remaining = (due - today).days
        if days_remaining < 0:
            status = "overdue"
        elif days_remaining == 0:
            status = "due_today"
        elif days_remaining <= 7:
            status = "due_soon"
        else:
            status = "upcoming"
        items.append(
            {
                "id": event.id,
                "name": event.name,
                "start_date": event.start_date,
                "due_date": event.due_date,
                "importance": event.importance.value,
                "days_remaining": days_remaining,
                "status": status,
            }
        )
    items.sort(
        key=lambda item: (item["days_remaining"], item["importance"], item["id"])
    )
    overdue = sum(1 for item in items if item["status"] == "overdue")
    due_today = sum(1 for item in items if item["status"] == "due_today")
    return {
        "reference_date": today.isoformat(),
        "total": len(items),
        "overdue": overdue,
        "due_today": due_today,
        "items": items,
    }


def conflicts_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """What overlaps? (Actual-schedule conflicts.)"""
    schedule = _schedule(document, start, end)
    conflicts = fixed_conflicts(schedule)
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "total": len(conflicts),
        "conflicts": conflicts,
    }


def feasibility_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """Can all requirements be satisfied? (Aggregate feasibility.)"""
    fixed = _schedule(document, start, end)
    flexible = _flexible_activities(document)
    _, feasibility = allocate_flexible(flexible, fixed, start, end)
    return feasibility.to_dict()


def violations_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """Which hard constraints are broken? (Schedule-level violations.)"""
    violations: list[dict[str, Any]] = []
    conflict_data = conflicts_report(document, start, end)
    for conflict in conflict_data["conflicts"]:
        violations.append(
            {
                "severity": "error",
                "category": "overlap",
                "left": conflict["left"],
                "right": conflict["right"],
            }
        )
    quota_data = quota_report(document, start, end)
    for activity in quota_data["activities"]:
        if not activity["min_met"]:
            violations.append(
                {
                    "severity": "error",
                    "category": "quota_deficit",
                    "activity_id": activity["id"],
                    "message": f"Quota deficit {activity['deficit_minutes']} minutes.",
                }
            )
        if not activity["max_respected"]:
            violations.append(
                {
                    "severity": "warning",
                    "category": "quota_ceiling",
                    "activity_id": activity["id"],
                    "message": f"Allocated {activity['over_ceiling_minutes']} minutes over ceiling.",
                }
            )
    violations.sort(key=lambda item: (0 if item["severity"] == "error" else 1, item["category"]))
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "total": len(violations),
        "errors": sum(1 for item in violations if item["severity"] == "error"),
        "warnings": sum(1 for item in violations if item["severity"] == "warning"),
        "violations": violations,
    }


def full_report(document: Any, start: date, end: date) -> dict[str, Any]:
    """The combined picture across every analysis dimension."""
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "conflicts": conflicts_report(document, start, end),
        "feasibility": feasibility_report(document, start, end),
        "quota": quota_report(document, start, end),
        "workload": workload_report(document, start, end),
        "availability": availability_report(document, start, end),
        "balance": balance_report(document, start, end),
        "deadlines": deadlines_report(document, start, end),
        "violations": violations_report(document, start, end),
    }
