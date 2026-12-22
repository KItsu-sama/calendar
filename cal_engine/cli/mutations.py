"""Commands that modify calendar state for the v2 CLI."""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..core.automation import AutomationState
from ..core.domain import (
    ActivityStatus,
    Priority as V2Priority,
    RecurrenceRule,
    RecurrenceType,
    activity_from_dict,
    exception_from_dict,
)
from ..core.models import (
    ActivityRule,
    CalendarException,
    RecurrenceType as LegacyRecurrenceType,
)
from ..core.models import (
    activity_rule_from_dict,
    calendar_exception_from_dict,
)
from .arguments import _v2_load, _v2_parse_json, _v2_save
from .output import _print_json


def _run_v2_mutation(args: argparse.Namespace) -> int:
    if args.command == "activity" and args.activity_command == "add":
        state = _v2_load(args)
        activity = activity_from_dict(_v2_parse_json(args.json))
        state.add_activity(activity)
        _v2_save(state, args)
        _print_json(activity.to_dict())
        return 0

    if args.command == "activity" and args.activity_command == "edit":
        state = _v2_load(args)
        data = _v2_parse_json(args.json)
        activity = activity_from_dict(data)
        target_id = args.id or activity.id
        if args.id and args.id != activity.id:
            raise ValueError(
                f"Activity ID '{args.id}' does not match JSON ID '{activity.id}'."
            )
        state.replace_activity(target_id, activity)
        _v2_save(state, args)
        _print_json(activity.to_dict())
        return 0

    if args.command == "activity" and args.activity_command == "remove":
        state = _v2_load(args)
        activity = state.remove_activity(args.id)
        _v2_save(state, args)
        _print_json(activity.to_dict())
        return 0

    if args.command == "activity" and args.activity_command == "complete":
        state = _v2_load(args)
        activity = state.require_activity(args.id)
        replacement = activity_from_dict(activity.to_dict())
        replacement.status = ActivityStatus.INACTIVE
        state.replace_activity(args.id, replacement)
        _v2_save(state, args)
        _print_json(replacement.to_dict())
        return 0

    if args.command == "exception" and args.exception_command == "add":
        state = _v2_load(args)
        exception = exception_from_dict(_v2_parse_json(args.json))
        state.add_exception(exception)
        _v2_save(state, args)
        _print_json(exception.to_dict())
        return 0

    if args.command == "exception" and args.exception_command == "remove":
        state = _v2_load(args)
        exception = state.remove_exception(args.id)
        _v2_save(state, args)
        _print_json(exception.to_dict())
        return 0

    if args.command == "data" and args.data_command == "backup":
        if not args.load:
            raise ValueError("data backup requires --load.")
        if not args.save:
            raise ValueError("data backup requires --save.")
        if args.load == args.save:
            raise ValueError("data backup source and destination must differ.")
        shutil.copy2(args.load, args.save)
        _print_json({"backup": True, "source": args.load, "destination": args.save})
        return 0

    if args.command == "data" and args.data_command == "restore":
        if not args.load:
            raise ValueError("data restore requires --load.")
        if not args.save:
            raise ValueError("data restore requires --save.")
        from ..core.storage import CalendarState

        state = CalendarState.load(args.load)
        state.save(args.save)
        _print_json(
            {"restored": True, "source": args.load, "destination": args.save}
        )
        return 0

    if args.command == "data" and args.data_command == "migrate":
        if not args.load:
            raise ValueError("data migrate requires --load.")
        if not args.save:
            raise ValueError("data migrate requires --save.")
        legacy = _LegacyCalendarState.load(args.load)
        document = _migrate_legacy(legacy)
        from ..core.storage import CalendarState

        v2_state = CalendarState(document)
        v2_state.save(args.save)
        _print_json(
            {
                "migrated": True,
                "source": args.load,
                "destination": args.save,
                "activities": len(document.activities),
                "exceptions": len(document.exceptions),
            }
        )
        return 0

    if args.command == "automation" and args.automation_command == "add":
        path = getattr(args, "automations", "automations.json")
        state = AutomationState.load(path) if Path(path).exists() else AutomationState(path=path)
        automation_data = _v2_parse_json(args.json)
        from ..core.automation import Automation

        automation = Automation(
            id=automation_data["id"],
            trigger=dict(automation_data.get("trigger", {})),
            action=dict(automation_data.get("action", {})),
            enabled=bool(automation_data.get("enabled", True)),
        )
        state.add_automation(automation)
        state.save()
        _print_json(automation.to_dict())
        return 0

    if args.command == "automation" and args.automation_command == "enable":
        return _toggle_automation(args, True)

    if args.command == "automation" and args.automation_command == "disable":
        return _toggle_automation(args, False)

    if args.command == "automation" and args.automation_command == "remove":
        path = getattr(args, "automations", "automations.json")
        state = AutomationState.load(path)
        automation = state.remove_automation(args.id)
        state.save()
        _print_json(automation.to_dict())
        return 0

    raise ValueError(f"Unknown v2 command: {args.command}")


def _toggle_automation(args: argparse.Namespace, enabled: bool) -> int:
    path = getattr(args, "automations", "automations.json")
    state = AutomationState.load(path)
    automation = state.set_enabled(args.id, enabled)
    state.save()
    _print_json(automation.to_dict())
    return 0


def _recurrence_to_v2(rule: ActivityRule) -> RecurrenceRule:
    legacy_type = LegacyRecurrenceType(rule.recurrence.type)
    if legacy_type == LegacyRecurrenceType.NONE:
        v2_type = RecurrenceType.ONCE
    elif legacy_type == LegacyRecurrenceType.DAILY:
        v2_type = RecurrenceType.DAILY
    else:
        v2_type = RecurrenceType.WEEKLY
    return RecurrenceRule(
        type=v2_type,
        start_date=rule.recurrence.valid_from,
        end_date=rule.recurrence.valid_until,
        weekdays=list(rule.recurrence.days_of_week),
    )


@dataclass
class _LegacyCalendarState:
    rules: list[ActivityRule]
    exceptions: list[CalendarException]

    @classmethod
    def load(cls, path: str | Path) -> "_LegacyCalendarState":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Could not load legacy calendar '{path}': {error}") from None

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


def _migrate_legacy(legacy: _LegacyCalendarState):
    """Best-effort migration of a v1 (rule-based) calendar to a v2 document."""
    from ..core.domain import (
        ActivityStatus,
        Availability,
        DueEvent,
        FixedActivity,
        FlexibleActivity,
        Importance,
        Quota,
        QuotaPeriod,
        RecurrenceRule,
        Relationship,
        SessionConstraints,
        TimeInterval,
    )

    activities = []
    for rule in legacy.rules:
        tc = rule.time_constraints
        base_metadata = {
            "priority": rule.priority.value,
            "flexibility": rule.flexibility.value,
            "group_ids": list(rule.group_ids),
        }
        if tc.deadline:
            base_metadata["deadline"] = tc.deadline
        if tc.allowed_days:
            base_metadata["allowed_days"] = list(tc.allowed_days)
        if rule.move_options and rule.move_options.preferred_days:
            base_metadata["preferred_days"] = list(rule.move_options.preferred_days)

        if rule.flexibility.value == "FIXED":
            window = tc.fixed_interval
            start_time = window.start_time if window else "00:00"
            end_time = window.end_time if window else "00:00"
            activities.append(
                FixedActivity(
                    id=rule.id,
                    name=rule.name,
                    start_time=start_time,
                    end_time=end_time,
                    date=tc.date,
                    recurrence=_recurrence_to_v2(rule),
                    status=ActivityStatus.ACTIVE,
                    metadata=dict(base_metadata),
                )
            )
        else:
            minimum = tc.min_duration_minutes or 0
            maximum = tc.max_duration_minutes or minimum
            activities.append(
                FlexibleActivity(
                    id=rule.id,
                    name=rule.name,
                    quota=Quota(min=minimum, max=maximum, period=QuotaPeriod.WEEKLY),
                    session=SessionConstraints(
                        min=min(minimum, 60) if minimum else 15,
                        max=maximum if maximum else 60,
                    ),
                    availability=Availability(
                        allowed_days=list(tc.allowed_days),
                        allowed_windows=[
                            TimeInterval(
                                start_time=window.start_time, end_time=window.end_time
                            )
                            for window in tc.allowed_windows
                        ],
                    ),
                    priority=V2Priority(rule.priority.value.lower()),
                    required=rule.flexibility.value != "OPTIONAL",
                    status=ActivityStatus.ACTIVE,
                    metadata=dict(base_metadata),
                )
            )

    exceptions = []
    from ..core.domain import (
        ActivityException,
        OccurrenceAction,
        TimeInterval,
    )

    action_map = {
        "CANCEL": OccurrenceAction.CANCEL,
        "MOVE": OccurrenceAction.MOVE,
        "MODIFY": OccurrenceAction.CHANGE_TIME,
    }
    for exception in legacy.exceptions:
        exceptions.append(
            ActivityException(
                id=exception.id,
                target_activity_id=exception.rule_id,
                occurrence_date=exception.target_date,
                action=action_map[exception.action.value],
                replacement_time=(
                    TimeInterval(
                        start_time=exception.new_time.start_time,
                        end_time=exception.new_time.end_time,
                    )
                    if exception.new_time
                    else None
                ),
                replacement_date=exception.new_date,
            )
        )

    from ..core.domain import CalendarDocument

    return CalendarDocument(
        activities=activities,
        exceptions=exceptions,
        relationships=[
            Relationship(parent_id="root", child_id=rule.id) for rule in legacy.rules
        ],
        version=2,
    )


def _updated_rule(rule, args, reference):
    """Create an updated ActivityRule from --change arguments."""
    import copy

    from ..core.models import (
        Flexibility,
        Priority,
        Recurrence,
        RecurrenceType,
        TimeConstraints,
        TimeWindow,
    )
    from .parser import parse_time_range

    updated = copy.deepcopy(rule)
    if args.time:
        tr = parse_time_range(args.time)
        updated.time_constraints.fixed_interval = TimeWindow(tr.start_time, tr.end_time)
    if args.priority:
        updated.priority = Priority(args.priority)
    if args.days:
        updated.recurrence = Recurrence(
            type=RecurrenceType.WEEKLY,
            days_of_week=[d.upper()[:3] for d in args.days],
        )
    elif args.daily:
        updated.recurrence = Recurrence(type=RecurrenceType.DAILY)
    if args.date:
        updated.time_constraints.date = args.date
    return updated
