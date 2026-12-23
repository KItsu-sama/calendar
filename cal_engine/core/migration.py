"""Migration boundary for legacy version-1 calendar documents."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .domain import (
    Activity,
    ActivityException,
    ActivityStatus,
    Availability,
    CalendarDocument,
    FixedActivity,
    FlexibleActivity,
    OccurrenceAction,
    Priority,
    Quota,
    QuotaPeriod,
    RecurrenceRule,
    RecurrenceType,
    SchedulingPolicy,
    SessionConstraints,
    TimeInterval,
)
from .models import (
    ActivityRule,
    CalendarException,
    ExceptionAction,
    Flexibility,
    RecurrenceType as LegacyRecurrenceType,
    activity_rule_from_dict,
    calendar_exception_from_dict,
)


@dataclass
class LegacyCalendarState:
    rules: list[ActivityRule]
    exceptions: list[CalendarException]

    @classmethod
    def load(cls, path: str | Path) -> "LegacyCalendarState":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Could not load legacy calendar '{path}': {error}") from None
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: object) -> "LegacyCalendarState":
        if not isinstance(data, dict):
            raise ValueError("Legacy calendar state must be a JSON object.")
        if data.get("version") != 1:
            raise ValueError("Legacy calendar state must use version 1.")
        rules = data.get("rules")
        exceptions = data.get("exceptions")
        if not isinstance(rules, list) or not isinstance(exceptions, list):
            raise ValueError("Legacy calendar state requires rules and exceptions arrays.")
        try:
            return cls(
                rules=[activity_rule_from_dict(item) for item in rules],
                exceptions=[
                    calendar_exception_from_dict(item) for item in exceptions
                ],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid legacy calendar state: {error}") from None


def _recurrence(rule: ActivityRule) -> RecurrenceRule:
    legacy_type = LegacyRecurrenceType(rule.recurrence.type)
    if legacy_type == LegacyRecurrenceType.NONE:
        recurrence_type = RecurrenceType.ONCE
    elif legacy_type == LegacyRecurrenceType.DAILY:
        recurrence_type = RecurrenceType.DAILY
    else:
        recurrence_type = RecurrenceType.WEEKLY
    return RecurrenceRule(
        type=recurrence_type,
        start_date=rule.recurrence.valid_from,
        end_date=rule.recurrence.valid_until,
        weekdays=list(rule.recurrence.days_of_week),
        except_days=list(rule.recurrence.except_days),
    )


def _policy(flexibility: Flexibility) -> SchedulingPolicy:
    return SchedulingPolicy(flexibility.value.lower())


def _fixed_activity(rule: ActivityRule) -> FixedActivity:
    constraints = rule.time_constraints
    interval = constraints.fixed_interval
    return FixedActivity(
        id=rule.id,
        name=rule.name,
        start_time=interval.start_time if interval else "00:00",
        end_time=interval.end_time if interval else "00:00",
        date=constraints.date,
        recurrence=_recurrence(rule),
        day_time_windows={
            day: TimeInterval(window.start_time, window.end_time)
            for day, window in constraints.day_time_windows.items()
        },
        availability=Availability(
            allowed_days=list(constraints.allowed_days),
            allowed_windows=[
                TimeInterval(window.start_time, window.end_time)
                for window in constraints.allowed_windows
            ],
        ),
        move_preferred_days=[
            day
            for day in (
                rule.move_options.preferred_days
                if rule.move_options
                else []
            )
        ],
        deadline=constraints.deadline,
        group_ids=list(rule.group_ids),
        status=ActivityStatus.ACTIVE,
        priority=Priority(rule.priority.value.lower()),
        scheduling_policy=_policy(rule.flexibility),
    )


def _flexible_activity(rule: ActivityRule) -> FlexibleActivity:
    constraints = rule.time_constraints
    minimum = constraints.min_duration_minutes or 0
    maximum = constraints.max_duration_minutes or minimum
    return FlexibleActivity(
        id=rule.id,
        name=rule.name,
        quota=Quota(
            min=minimum,
            max=maximum,
            period=QuotaPeriod.WEEKLY,
        ),
        session=SessionConstraints(
            min=min(minimum, 60) if minimum else 0,
            max=maximum if maximum else 0,
        ),
        availability=Availability(
            allowed_days=list(constraints.allowed_days),
            allowed_windows=[
                TimeInterval(window.start_time, window.end_time)
                for window in constraints.allowed_windows
            ],
        ),
        priority=Priority(rule.priority.value.lower()),
        required=rule.flexibility != Flexibility.OPTIONAL,
        deadline=constraints.deadline,
        group_ids=list(rule.group_ids),
        status=ActivityStatus.ACTIVE,
        scheduling_policy=_policy(rule.flexibility),
    )


def _exception(exception: CalendarException) -> ActivityException:
    action_map = {
        ExceptionAction.CANCEL: OccurrenceAction.CANCEL,
        ExceptionAction.MOVE: OccurrenceAction.MOVE,
        ExceptionAction.MODIFY: OccurrenceAction.CHANGE_TIME,
    }
    return ActivityException(
        id=exception.id,
        target_activity_id=exception.rule_id,
        occurrence_date=exception.target_date,
        action=action_map[exception.action],
        replacement_time=(
            TimeInterval(
                exception.new_time.start_time,
                exception.new_time.end_time,
            )
            if exception.new_time
            else None
        ),
        replacement_date=exception.new_date,
    )


def migrate_legacy_document(data: object) -> CalendarDocument:
    """Convert a version-1 JSON-compatible document to the canonical model."""
    legacy = LegacyCalendarState.from_dict(data)
    activities: list[Activity] = [
        _fixed_activity(rule)
        if rule.flexibility in (Flexibility.FIXED, Flexibility.CHANGEABLE)
        else _flexible_activity(rule)
        for rule in legacy.rules
    ]
    return CalendarDocument(
        activities=activities,
        exceptions=[_exception(item) for item in legacy.exceptions],
        relationships=[],
        version=2,
    )
