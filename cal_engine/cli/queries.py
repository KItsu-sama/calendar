"""Read-only commands for the v2 CLI."""

from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from shlex import split as shlex_split
from typing import Any

from ..core.analysis import (
    availability_report,
    balance_report,
    conflicts_report,
    deadlines_report,
    feasibility_report,
    full_report,
    quota_report,
    violations_report,
    workload_report,
)
from ..core.automation import AutomationState
from ..core.domain import AtEvent, DueEvent, FixedActivity, FlexibleActivity
from ..debuger.context import DiagnosticContext, diagnostic_context
from ..core.scheduler import allocate_flexible, fixed_conflicts
from ..core.resolver import ScheduleResolver, recurrence_dates
from ..core.storage import StorageError
from .arguments import _v2_load, _v2_parse_date, _v2_parse_json
from .output import _print_json


def _run_v2_query(args: argparse.Namespace) -> int:
    # Read-only queries ignore --save; mutations persist state via --save.

    if args.command == "data":
        return _run_data_query(args)
    if args.command == "activity":
        return _run_activity_query(args)
    if args.command == "rule":
        return _run_rule_query(args)
    if args.command == "constraint":
        return _run_constraint_query(args)
    if args.command == "exception":
        return _run_exception_query(args)
    if args.command == "schedule":
        return _run_schedule_query(args)
    if args.command == "analyze":
        return _run_analyze_query(args)
    if args.command == "time":
        return _run_time_query(args)
    if args.command == "task":
        return _run_task_query(args)
    if args.command == "project":
        return _run_project_query(args)
    if args.command == "assistant":
        return _run_assistant_query(args)
    if args.command == "automation":
        return _run_automation_query(args)
    if args.command == "debug":
        return _run_debug_query(args)
    if args.command == "test":
        return _run_test_query(args)

    raise ValueError(f"Unknown v2 command: {args.command}")


def _window(args: argparse.Namespace) -> tuple[date, date]:
    start = _v2_parse_date(getattr(args, "start", None) or args.reference_date)
    end = _v2_parse_date(getattr(args, "end", None) or args.reference_date)
    if start > end:
        raise ValueError("Schedule start date must be on or before end date.")
    return start, end


# ---------------------------------------------------------------- data queries

def _run_data_query(args: argparse.Namespace) -> int:
    if args.data_command == "validate":
        try:
            _v2_load(args)
        except StorageError as error:
            _print_json(
                {
                    "valid": False,
                    "errors": [{"code": "invalid_calendar", "message": str(error)}],
                }
            )
            return 1
        _print_json({"valid": True, "errors": []})
        return 0

    state = _v2_load(args)

    if args.data_command == "inspect":
        activities = state.activities
        by_type: dict[str, int] = {}
        for item in activities:
            by_type[item.type.value] = by_type.get(item.type.value, 0) + 1
        _print_json(
            {
                "activities": len(activities),
                "by_type": by_type,
                "exceptions": len(state.exceptions),
                "relationships": len(state.relationships),
                "activity_ids": [item.id for item in activities],
                "exception_ids": [item.id for item in state.exceptions],
            }
        )
        return 0

    if args.data_command == "export":
        _print_json(state.to_dict())
        return 0

    if args.data_command == "import":
        try:
            _v2_load(args)
        except StorageError as error:
            _print_json(
                {
                    "imported": False,
                    "errors": [{"code": "invalid_calendar", "message": str(error)}],
                }
            )
            return 1
        document = _v2_load(args).document
        _print_json(
            {
                "imported": True,
                "activities": len(document.activities),
                "exceptions": len(document.exceptions),
                "relationships": len(document.relationships),
            }
        )
        return 0

    raise ValueError(f"Unknown v2 command: data {args.data_command}")


# ------------------------------------------------------------- activity queries

def _run_activity_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)

    if args.activity_command == "list":
        _print_json([item.to_dict() for item in state.activities])
        return 0

    if args.activity_command == "get":
        activity = state.get_activity(args.id)
        if activity is None:
            raise ValueError(f"Unknown activity '{args.id}'.")
        _print_json(activity.to_dict())
        return 0

    #NOTE Future activity commands (see command.txt):
    #   move   — Explicitly move an activity
    #   copy   — Duplicate an activity
    #   split  — Divide an activity into sessions
    #   merge  — Combine compatible activities
    #   cancel — Preserve the activity record but mark it cancelled
    #   history— Track changes
    #
    # Design consideration — remove / cancel / complete must differ:
    #   remove:   Delete an activity from the calendar.
    #   cancel:   Preserve the activity record but mark it cancelled.
    #   complete: Record successful completion.
    raise ValueError(f"Unknown v2 command: activity {args.activity_command}")


# ---------------------------------------------------------------- rule queries

def _rule_entry(activity) -> dict:
    if isinstance(activity, FixedActivity):
        timing = activity.date or (activity.recurrence.type.value if activity.recurrence else "none")
        return {
            "id": activity.id,
            "name": activity.name,
            "kind": "fixed_commitment",
            "timing": timing,
            "times": f"{activity.start_time}-{activity.end_time}",
            "status": activity.status.value,
        }
    if isinstance(activity, FlexibleActivity):
        return {
            "id": activity.id,
            "name": activity.name,
            "kind": "quota_rule",
            "quota": f"{activity.quota.min}-{activity.quota.max} {activity.quota.period.value}",
            "session": f"{activity.session.min}-{activity.session.min if False else activity.session.max} min",
            "priority": activity.priority.value,
            "required": activity.required,
            "status": activity.status.value,
        }
    if isinstance(activity, DueEvent):
        return {
            "id": activity.id,
            "name": activity.name,
            "kind": "deadline_rule",
            "window": f"{activity.start_date} -> {activity.due_date}",
            "importance": activity.importance.value,
            "status": activity.status.value,
        }
    if isinstance(activity, AtEvent):
        return {
            "id": activity.id,
            "name": activity.name,
            "kind": "reminder_rule",
            "when": activity.datetime,
            "importance": activity.importance.value,
            "status": activity.status.value,
        }
    return {"id": activity.id, "name": activity.name, "kind": activity.type.value}


def _run_rule_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)

    if args.rule_command == "list":
        _print_json([_rule_entry(activity) for activity in state.activities])
        return 0

    if args.rule_command == "check":
        start, end = _window(args)
        violations: list[dict] = []
        for activity in state.activities:
            entry = _rule_entry(activity)
            if isinstance(activity, FlexibleActivity):
                if activity.quota.min > activity.quota.max:
                    violations.append(
                        {
                            "rule_id": activity.id,
                            "severity": "error",
                            "category": "quota",
                            "message": "quota min exceeds max.",
                        }
                    )
                if activity.session.min > activity.session.max:
                    violations.append(
                        {
                            "rule_id": activity.id,
                            "severity": "error",
                            "category": "session",
                            "message": "session min exceeds max.",
                        }
                    )
            if isinstance(activity, FixedActivity) and activity.date is None and activity.recurrence is None:
                violations.append(
                    {
                        "rule_id": activity.id,
                        "severity": "error",
                        "category": "timing",
                        "message": "fixed activity requires a date or recurrence.",
                    }
                )
        for exception in state.exceptions:
            if not state.get_activity(exception.target_activity_id):
                violations.append(
                    {
                        "rule_id": exception.id,
                        "severity": "error",
                        "category": "exception",
                        "message": f"targets unknown activity '{exception.target_activity_id}'.",
                    }
                )
        schedule = ScheduleResolver(state.document).build_actual_schedule(start, end)
        for conflict in fixed_conflicts(schedule):
            violations.append(
                {
                    "rule_id": f"{conflict['left']['activity_id']}+{conflict['right']['activity_id']}",
                    "severity": "error",
                    "category": "overlap",
                    "message": "schedule overlap.",
                    "left": conflict["left"],
                    "right": conflict["right"],
                }
            )
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "all_rules_satisfied": len(violations) == 0,
                "violations": violations,
            }
        )
        return 0

    if args.rule_command == "explain":
        target = state.get_activity(args.id)
        if target is None:
            raise ValueError(f"Unknown activity '{args.id}'.")
        entry = _rule_entry(target)
        requirements: list[str] = []
        if isinstance(target, FixedActivity):
            requirements.append(f"Occurs {entry['timing']} at {entry['times']}.")
        if isinstance(target, FlexibleActivity):
            requirements.append(
                f"Requires {target.quota.min}-{target.quota.max} minutes "
                f"({target.quota.period.value}) in sessions of "
                f"{target.session.min}-{target.session.max} minutes."
            )
            if not target.required:
                requirements.append("Optional: up to quota.max minutes may be scheduled.")
        if isinstance(target, (DueEvent, AtEvent)):
            requirements.append(f"Importance: {target.importance.value}.")
        _print_json(
            {
                "id": target.id,
                "type": target.type.value,
                "rule": entry["kind"],
                "summary": entry,
                "requirements": requirements,
                "status": target.status.value,
            }
        )
        return 0

    raise ValueError(f"Unknown v2 command: rule {args.rule_command}")


# -------------------------------------------------------------- exception queries

def _run_exception_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)

    if args.exception_command == "list":
        _print_json([item.to_dict() for item in state.exceptions])
        return 0

    if args.exception_command == "get":
        exception = state.get_exception(args.id)
        if exception is None:
            raise ValueError(f"Unknown exception '{args.id}'.")
        _print_json(exception.to_dict())
        return 0

    raise ValueError(f"Unknown v2 command: exception {args.exception_command}")


# ------------------------------------------------------------- schedule queries

def _session_key(item) -> tuple:
    return (
        item.activity_id,
        item.source_date,
        item.start.time().isoformat(),
        item.end.time().isoformat(),
    )


def _run_schedule_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)
    start, end = _window(args)
    resolver = ScheduleResolver(state.document)
    flexible = [item for item in state.activities if isinstance(item, FlexibleActivity)]

    if args.schedule_command == "show":
        schedule = resolver.build_actual_schedule(start, end)
        _print_json([item.to_dict() for item in schedule])
        return 0

    if args.schedule_command == "generate":
        fixed = resolver.build_actual_schedule(start, end)
        sessions, feasibility = allocate_flexible(flexible, fixed, start, end)
        _print_json(
            {
                "sessions": [item.to_dict() for item in sessions],
                "feasibility": feasibility.to_dict(),
            }
        )
        return 0

    if args.schedule_command == "preview":
        fixed = resolver.build_actual_schedule(start, end)
        sessions, _feasibility = allocate_flexible(flexible, fixed, start, end)
        actual_keys = {_session_key(item) for item in fixed}
        proposed_keys = {_session_key(item) for item in sessions}
        added = [item.to_dict() for item in sessions if _session_key(item) not in actual_keys]
        removed = [item.to_dict() for item in fixed if _session_key(item) not in proposed_keys]
        unchanged = len(fixed) - len(removed)
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "actual_count": len(fixed),
                "proposed_count": len(sessions),
                "added": added,
                "removed": removed,
                "unchanged": unchanged,
                "summary": {
                    "would_add": len(added),
                    "would_remove": len(removed),
                },
            }
        )
        return 0

    if args.schedule_command == "optimize":
        fixed = resolver.build_actual_schedule(start, end)
        sessions, feasibility = allocate_flexible(flexible, fixed, start, end)
        before_daily: dict[str, int] = {}
        for item in fixed:
            day = item.start.date().isoformat()
            before_daily[day] = before_daily.get(day, 0) + int((item.end - item.start).total_seconds() // 60)
        after_daily: dict[str, int] = dict(before_daily)
        for item in sessions:
            day = item.start.date().isoformat()
            after_daily[day] = after_daily.get(day, 0) + int((item.end - item.start).total_seconds() // 60)

        def stddev(values: list[int]) -> float:
            if not values:
                return 0.0
            average = sum(values) / len(values)
            return (sum((v - average) ** 2 for v in values) / len(values)) ** 0.5

        before_values = sorted(before_daily.values())
        after_values = sorted(after_daily.values())
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "sessions": [item.to_dict() for item in sessions],
                "improvement": {
                    "allocated_minutes_before": sum(before_values),
                    "allocated_minutes_after": sum(after_values),
                    "deficit_minutes": feasibility.deficit_minutes,
                    "daily_stddev_before": round(stddev(before_values), 3),
                    "daily_stddev_after": round(stddev(after_values), 3),
                },
            }
        )
        return 0

    if args.schedule_command == "reschedule":
        schedule = resolver.build_actual_schedule(start, end)
        scheduled_keys = {
            (item.activity_id, item.source_date) for item in schedule
        }
        disruptions: list[dict] = []
        probe_start = start - timedelta(days=1)
        probe_end = end + timedelta(days=1)
        for activity in state.activities:
            if not isinstance(activity, FixedActivity):
                continue
            occurrences = []
            if activity.date:
                occurrences = [date.fromisoformat(activity.date)]
            elif activity.recurrence:
                occurrences = list(
                    recurrence_dates(activity.recurrence, probe_start, probe_end, probe_start)
                )
            for occurrence in occurrences:
                if not (start <= occurrence <= end):
                    continue
                key = (activity.id, occurrence.isoformat())
                exception = next(
                    (
                        item
                        for item in state.exceptions
                        if item.target_activity_id == activity.id
                        and item.occurrence_date == occurrence.isoformat()
                    ),
                    None,
                )
                if exception:
                    if exception.action.value == "cancel":
                        if key not in scheduled_keys:
                            disruptions.append(
                                {
                                    "activity_id": activity.id,
                                    "date": occurrence.isoformat(),
                                    "action": "cancelled",
                                }
                            )
                    elif exception.action.value == "move":
                        disruptions.append(
                            {
                                "activity_id": activity.id,
                                "date": occurrence.isoformat(),
                                "action": "moved",
                                "to": exception.replacement_date,
                            }
                        )
                elif key not in scheduled_keys:
                    disruptions.append(
                        {
                            "activity_id": activity.id,
                            "date": occurrence.isoformat(),
                            "action": "missed",
                        }
                    )
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "recovered_schedule": [item.to_dict() for item in schedule],
                "disruptions": disruptions,
                "summary": {
                    "recovered": len(schedule),
                    "disruptions": len(disruptions),
                },
            }
        )
        return 0

    if args.schedule_command == "apply":
        proposed_raw = _v2_parse_json(args.json)
        if not isinstance(proposed_raw, list):
            raise ValueError("schedule apply expects a JSON array of sessions.")
        known_ids = {item.id for item in state.activities}
        applied: list[dict] = []
        for entry in proposed_raw:
            activity_id = entry.get("activity_id")
            source_date = entry.get("source_date")
            start_text = entry.get("start")
            end_text = entry.get("end")
            if not activity_id or not source_date or not start_text or not end_text:
                raise ValueError(
                    "Each proposed session needs activity_id, source_date, start, and end."
                )
            if activity_id not in known_ids:
                raise ValueError(f"Unknown activity '{activity_id}'.")
            session_date = date.fromisoformat(source_date)
            if not (start <= session_date <= end):
                raise ValueError(f"Session {activity_id} on {source_date} is outside the window.")
            session_start = datetime.fromisoformat(start_text)
            session_end = datetime.fromisoformat(end_text)
            if session_end <= session_start:
                raise ValueError(f"Session {activity_id} ends before it starts.")
            applied.append(
                {
                    "activity_id": activity_id,
                    "source_date": session_date.isoformat(),
                    "start": session_start.isoformat(),
                    "end": session_end.isoformat(),
                    "duration_minutes": int(
                        (session_end - session_start).total_seconds() // 60
                    ),
                }
            )
        fixed = resolver.build_actual_schedule(start, end)
        _print_json(
            {
                "applied": True,
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "applied_sessions": applied,
                "actual_sessions": [item.to_dict() for item in fixed],
                "summary": {
                    "applied_count": len(applied),
                    "actual_count": len(fixed),
                },
            }
        )
        return 0

    if args.schedule_command == "compare":
        compare_start = _v2_parse_date(
            getattr(args, "compare_start", None) or args.reference_date
        )
        compare_end = _v2_parse_date(
            getattr(args, "compare_end", None) or args.reference_date
        )
        if compare_start > compare_end:
            raise ValueError("Compare start date must be on or before compare end date.")

        def window_load(window_start: date, window_end: date) -> dict[str, Any]:
            intervals = ScheduleResolver(state.document).build_actual_schedule(
                window_start, window_end
            )
            daily: dict[str, int] = {}
            activity_ids: set[str] = set()
            for item in intervals:
                day = item.start.date().isoformat()
                daily[day] = daily.get(day, 0) + int((item.end - item.start).total_seconds() // 60)
                activity_ids.add(item.activity_id)
            return {
                "start": window_start.isoformat(),
                "end": window_end.isoformat(),
                "daily": {day: daily[day] for day in sorted(daily)},
                "total_minutes": sum(daily.values()),
                "activity_ids": sorted(activity_ids),
            }

        left = window_load(start, end)
        right = window_load(compare_start, compare_end)
        left_ids = set(left["activity_ids"])
        right_ids = set(right["activity_ids"])
        all_days = sorted(set(left["daily"]) | set(right["daily"]))
        daily_difference: list[dict] = []
        for day in all_days:
            a = left["daily"].get(day, 0)
            b = right["daily"].get(day, 0)
            daily_difference.append({"date": day, "a": a, "b": b, "diff": b - a})
        _print_json(
            {
                "window_a": left,
                "window_b": right,
                "only_in_a": sorted(left_ids - right_ids),
                "only_in_b": sorted(right_ids - left_ids),
                "common": sorted(left_ids & right_ids),
                "daily_difference": daily_difference,
            }
        )
        return 0

    raise ValueError(f"Unknown v2 command: schedule {args.schedule_command}")


# ---------------------------------------------------------------- analyze queries

def _run_analyze_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)
    start, end = _window(args)

    handlers = {
        "conflicts": conflicts_report,
        "feasibility": feasibility_report,
        "quota": quota_report,
        "workload": workload_report,
        "availability": availability_report,
        "balance": balance_report,
        "deadlines": deadlines_report,
        "violations": violations_report,
        "report": full_report,
    }
    result = handlers[args.analyze_command](state.document, start, end)
    _print_json(result)
    return 0


# ------------------------------------------------------------------- time queries

def _run_time_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)
    start, end = _window(args)

    if args.time_command == "available":
        _print_json(availability_report(state.document, start, end))
        return 0

    if args.time_command == "occupied":
        report = workload_report(state.document, start, end)
        _print_json(
            {
                "window": report["window"],
                "total_occupied_minutes": report["total_minutes"],
                "by_date": report["by_date"],
                "by_activity": report["by_activity"],
            }
        )
        return 0

    if args.time_command == "remaining":
        quota_data = quota_report(state.document, start, end)
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "remaining_by_activity": [
                    {
                        "id": entry["id"],
                        "name": entry["name"],
                        "required_minutes": entry["required_minutes"],
                        "allocated_minutes": entry["allocated_minutes"],
                        "remaining_minutes": entry["deficit_minutes"],
                    }
                    for entry in quota_data["activities"]
                    if entry["required_minutes"] > entry["allocated_minutes"]
                ],
            }
        )
        return 0

    if args.time_command == "aggregate":
        workload = workload_report(state.document, start, end)
        availability = availability_report(state.document, start, end)
        quota = quota_report(state.document, start, end)
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "occupied_minutes": workload["total_minutes"],
                "available_minutes": availability["total_free_minutes"],
                "required_minutes": sum(
                    entry["required_minutes"] for entry in quota["activities"]
                ),
                "deficit_minutes": sum(
                    entry["deficit_minutes"] for entry in quota["activities"]
                ),
            }
        )
        return 0

    if args.time_command == "estimate":
        availability = availability_report(state.document, start, end)
        free_by_date = {
            entry["date"]: entry["free_minutes"] for entry in availability["by_date"]
        }
        quota_data = quota_report(state.document, start, end)
        estimates: list[dict] = []
        window_start = start
        for entry in quota_data["activities"]:
            remaining = entry["deficit_minutes"]
            if remaining <= 0:
                continue
            cumulative = 0
            estimate_date = None
            day = window_start
            while day <= end:
                cumulative += free_by_date.get(day.isoformat(), 0)
                if cumulative >= remaining:
                    estimate_date = day.isoformat()
                    break
                day += timedelta(days=1)
            estimates.append(
                {
                    "id": entry["id"],
                    "name": entry["name"],
                    "remaining_minutes": remaining,
                    "estimated_complete": estimate_date,
                }
            )
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "estimates": estimates,
            }
        )
        return 0

    if args.time_command == "distribute":
        availability = availability_report(state.document, start, end)
        free_by_date = {
            entry["date"]: entry["free_minutes"] for entry in availability["by_date"]
        }
        total_free = sum(free_by_date.values())
        quota_data = quota_report(state.document, start, end)
        distribution: list[dict] = []
        for entry in quota_data["activities"]:
            required = entry["deficit_minutes"]
            if required <= 0 or total_free <= 0:
                continue
            per_day: dict[str, int] = {}
            remaining = required
            for day in sorted(free_by_date):
                share = round(required * free_by_date[day] / total_free)
                take = min(share, remaining)
                if take:
                    per_day[day] = take
                    remaining -= take
            if remaining and per_day:
                last_day = sorted(per_day)[-1]
                per_day[last_day] = per_day[last_day] + remaining
            distribution.append(
                {"id": entry["id"], "name": entry["name"], "minutes": required, "per_day": per_day}
            )
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "distribution": distribution,
            }
        )
        return 0

    raise ValueError(f"Unknown v2 command: time {args.time_command}")


# ------------------------------------------------------------- assistant queries

def _run_assistant_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)

    if args.assistant_command == "ask":
        question = args.question.lower()
        matches: list[dict] = []
        for activity in state.activities:
            text = f"{activity.id} {activity.name}".lower()
            if question in text:
                matches.append({"type": "activity", **activity.to_dict()})
        for exception in state.exceptions:
            text = f"{exception.id} {exception.target_activity_id} {exception.action.value}".lower()
            if question in text:
                matches.append({"type": "exception", **exception.to_dict()})
        _print_json(
            {
                "question": args.question,
                "matches": matches,
                "summary": f"Found {len(matches)} match(es) for '{args.question}'.",
            }
        )
        return 0

    if args.assistant_command == "plan":
        start, end = _window(args)
        flexible = [item for item in state.activities if isinstance(item, FlexibleActivity)]
        fixed = ScheduleResolver(state.document).build_actual_schedule(start, end)
        sessions, feasibility = allocate_flexible(flexible, fixed, start, end)
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "plan": [item.to_dict() for item in sessions],
                "feasible": feasibility.feasible,
                "deficit_minutes": feasibility.deficit_minutes,
            }
        )
        return 0

    if args.assistant_command == "review":
        start, end = _window(args)
        violations = violations_report(state.document, start, end)
        quota = quota_report(state.document, start, end)
        balance = balance_report(state.document, start, end)
        issues = [item for item in violations["violations"] if item["severity"] == "error"]
        issues += [
            {
                "category": "quota_deficit",
                "activity_id": entry["id"],
                "message": f"{entry['deficit_minutes']} minutes short of quota.",
            }
            for entry in quota["activities"]
            if not entry["min_met"]
        ]
        score = 100
        score -= min(60, 10 * len(issues))
        if balance["balance_score"] is not None:
            score -= int((1.0 - balance["balance_score"]) * 20)
        score = max(0, score)
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "health_score": score,
                "issues": issues,
                "balance_score": balance["balance_score"],
                "all_requirements_met": quota["all_requirements_met"],
            }
        )
        return 0

    if args.assistant_command == "explain":
        target = state.get_activity(args.id)
        if target is None:
            exception = state.get_exception(args.id)
            if exception is None:
                raise ValueError(f"Unknown item '{args.id}'.")
            _print_json(
                {
                    "id": exception.id,
                    "type": "exception",
                    "explanation": (
                        f"Overrides occurrence '{exception.target_activity_id}' on "
                        f"{exception.occurrence_date} with action {exception.action.value}."
                    ),
                }
            )
            return 0
        requirements = []
        if isinstance(target, FixedActivity):
            requirements.append(f"Fixed at {target.start_time}-{target.end_time} on {target.date or 'recurrence'}.")
        if isinstance(target, FlexibleActivity):
            requirements.append(f"Quota {target.quota.min}-{target.quota.max} minutes ({target.quota.period.value}).")
        if isinstance(target, (DueEvent, AtEvent)):
            requirements.append(f"Due/timing importance: {target.importance.value}.")
        _print_json(
            {
                "id": target.id,
                "type": target.type.value,
                "explanation": f"{target.name} is a {target.type.value} activity.",
                "requirements": requirements,
                "status": target.status.value,
            }
        )
        return 0

    if args.assistant_command == "suggest":
        start, end = _window(args)
        quota = quota_report(state.document, start, end)
        balance = balance_report(state.document, start, end)
        availability = availability_report(state.document, start, end)
        suggestions: list[dict] = []
        for entry in quota["activities"]:
            if not entry["min_met"]:
                suggestions.append(
                    {
                        "activity_id": entry["id"],
                        "suggestion": f"Schedule {entry['deficit_minutes']} more minutes in available blocks.",
                    }
                )
        if balance["balance_score"] is not None and balance["balance_score"] < 0.7:
            suggestions.append(
                {
                    "suggestion": "Daily load is unbalanced; shift work to lighter days.",
                    "balance_score": balance["balance_score"],
                }
            )
        if availability["total_free_minutes"] == 0:
            suggestions.append(
                {"suggestion": "No free time remains in the window; reduce commitments or widen the window."}
            )
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "suggestions": suggestions,
            }
        )
        return 0

    if args.assistant_command == "propose":
        start, end = _window(args)
        flexible = [item for item in state.activities if isinstance(item, FlexibleActivity)]
        fixed = ScheduleResolver(state.document).build_actual_schedule(start, end)
        sessions, feasibility = allocate_flexible(flexible, fixed, start, end)
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "proposal": [item.to_dict() for item in sessions],
                "feasibility": feasibility.to_dict(),
            }
        )
        return 0

    raise ValueError(f"Unknown v2 command: assistant {args.assistant_command}")


# ------------------------------------------------------------ automation queries

def _run_automation_query(args: argparse.Namespace) -> int:
    path = getattr(args, "automations", "automations.json")
    if not Path(path).exists():
        _print_json({"automations": [], "path": path})
        return 0
    state = AutomationState.load(path)
    _print_json({"automations": [item.to_dict() for item in state.automations], "path": path})
    return 0


# ------------------------------------------------------------------- debug queries

def _run_debug_query(args: argparse.Namespace) -> int:
    if args.debug_command == "status":
        loaded = bool(args.load)
        summary: dict = {"loaded": loaded}
        if loaded:
            try:
                state = _v2_load(args)
                summary = {
                    "activities": len(state.activities),
                    "exceptions": len(state.exceptions),
                    "relationships": len(state.relationships),
                }
            except StorageError as error:
                summary = {"load_error": str(error)}
        _print_json(
            {
                "python": sys.version,
                "cwd": os.getcwd(),
                "commands": sorted(
                    {
                        "data",
                        "activity",
                        "rule",
                        "exception",
                        "schedule",
                        "analyze",
                        "time",
                        "assistant",
                        "automation",
                        "debug",
                        "test",
                    }
                ),
                "calendar": summary,
            }
        )
        return 0

    if args.debug_command == "trace":
        argv = shlex_split(args.target_command)
        context = DiagnosticContext(command=args.target_command, arguments=tuple(argv))
        exit_code = 0
        with diagnostic_context(context):
            from ..cli.dispatch import _execute_command

            try:
                exit_code = _execute_command(argv)
            except SystemExit as error:
                exit_code = int(error.code or 0)
        report = context.report()
        report["exit_code"] = exit_code
        _print_json(report)
        return 0

    if args.debug_command == "explain":
        explanations = {
            "schedule show": "Display the actual schedule for a window.",
            "schedule generate": "Generate proposed allocations for flexible activities.",
            "schedule preview": "Preview proposed changes against the actual schedule.",
            "schedule apply": "Persist approved changes to the calendar.",
            "schedule optimize": "Produce an improved allocation for a window.",
            "schedule reschedule": "Report disruptions and the recovered schedule.",
            "schedule compare": "Compare load and activities across two windows.",
            "analyze conflicts": "List overlapping schedule items.",
            "analyze feasibility": "Answer whether all requirements can be satisfied.",
            "analyze quota": "Check per-activity minimum and maximum requirements.",
            "analyze workload": "Summarize allocated minutes per activity and day.",
            "analyze availability": "Summarize free time per day.",
            "analyze balance": "Assess how reasonably load is distributed.",
            "analyze deadlines": "List event deadline status.",
            "analyze violations": "List broken hard constraints.",
            "analyze report": "Combined report across every analysis dimension.",
        }
        text = explanations.get(args.target_command, f"No explanation recorded for '{args.target_command}'.")
        _print_json({"command": args.target_command, "explanation": text})
        return 0

    raise ValueError(f"Unknown v2 command: debug {args.debug_command}")


# -------------------------------------------------------------------- test queries

def _run_test_query(args: argparse.Namespace) -> int:
    if args.test_command == "run":
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "tests", "-q"],
            capture_output=True,
            text=True,
            cwd=os.getcwd(),
        )
        output = completed.stdout + completed.stderr
        passed_match = re.search(r"(\d+) passed", output)
        failed_match = re.search(r"(\d+) failed", output)
        passed = int(passed_match.group(1)) if passed_match else 0
        failed = int(failed_match.group(1)) if failed_match else 0
        _print_json(
            {
                "exit_code": completed.returncode,
                "passed": passed,
                "failed": failed,
                "output": output[-4000:],
            }
        )
        return 0

    if args.test_command == "list":
        tests: list[dict] = []
        for path in sorted(glob.glob(os.path.join("tests", "test_*.py"))):
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    match = re.match(r"def (test_\w+)\b", line)
                    if match:
                        tests.append({"file": path, "name": match.group(1)})
        _print_json({"tests": tests})
        return 0

    raise ValueError(f"Unknown v2 command: test {args.test_command}")


# -------------------------------------------------------------- constraint queries (future)
def _run_constraint_query(args: argparse.Namespace) -> int:
    #NOTE Future: constraint list/check/explain — conditions scheduling must respect (see command.txt)
    state = _v2_load(args)
    if args.constraint_command == "list":
        _print_json({"constraints": [], "note": "constraint command not yet implemented"})
        return 0
    if args.constraint_command == "check":
        start, end = _window(args)
        _print_json(
            {
                "window": {"start": start.isoformat(), "end": end.isoformat()},
                "constraints_checked": [],
                "note": "constraint check not yet implemented",
            }
        )
        return 0
    if args.constraint_command == "explain":
        _print_json(
            {
                "id": args.id,
                "explanation": "constraint explain not yet implemented",
                "note": "constraint command not yet implemented",
            }
        )
        return 0
    raise ValueError(f"Unknown v2 command: constraint {args.constraint_command}")


# -------------------------------------------------------------- task queries (future)
def _run_task_query(args: argparse.Namespace) -> int:
    # Future: task add/edit/list/complete/defer/split/progress (see command.txt)
    if args.task_command == "list":
        _print_json({"tasks": [], "note": "task command not yet implemented"})
        return 0
    raise ValueError(f"Unknown v2 command: task {args.task_command}")


# ------------------------------------------------------------ project queries (future)
def _run_project_query(args: argparse.Namespace) -> int:
    # Future: project add/list/status/progress (see command.txt)
    if args.project_command == "list":
        _print_json({"projects": [], "note": "project command not yet implemented"})
        return 0
    raise ValueError(f"Unknown v2 command: project {args.project_command}")


# ── Legacy query-range compatibility shim for the desktop GUI ──
# The GUI's command bar (cal_engine/ui/commands.py) imports this from
# the old CLI queries module to resolve --from/--to/--date query windows.

def _query_range(args, reference: date) -> tuple[date, date]:
    """Return (start, end) dates from query arguments."""
    start = reference
    end = reference + timedelta(days=6)
    if getattr(args, "date", None):
        start = end = date.fromisoformat(args.date)
    else:
        if getattr(args, "from_date", None):
            start = date.fromisoformat(args.from_date)
        if getattr(args, "to_date", None):
            end = date.fromisoformat(args.to_date)
    return start, end
