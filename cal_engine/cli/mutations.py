"""Commands that modify calendar state for the v2 CLI."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from ..core.automation import AutomationState
from ..core.domain import (
    ActivityStatus,
    activity_from_dict,
    exception_from_dict,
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

    #NOTE Future activity commands (see command.txt):
    #   move   — Explicitly move an activity (ActivityException MOVE on an occurrence)
    #   copy   — Duplicate an activity (new id, same rule)
    #   split  — Divide an activity into sessions (allocate_flexible-style sessions)
    #   merge  — Combine compatible activities
    #   cancel — Preserve the activity record but mark it cancelled (distinct from remove/complete)
    #   history— Track changes (transaction log in core/transactions.py)
    #
    # Design consideration — remove / cancel / complete must differ:
    #   remove:   Delete an activity from the calendar.
    #   cancel:   Preserve the activity record but mark it cancelled.
    #   complete: Record successful completion.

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
        from ..core.storage import CalendarState

        state = CalendarState.load(args.load)
        state.save(args.save)
        _print_json(
            {
                "migrated": True,
                "source": args.load,
                "destination": args.save,
                "activities": len(state.activities),
                "exceptions": len(state.exceptions),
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


def _updated_rule(rule, args, reference):
    """Create an updated canonical fixed activity from --change arguments."""
    import copy

    from ..core.domain import FixedActivity, Priority, RecurrenceRule, RecurrenceType
    from .parser import parse_time_range

    if not isinstance(rule, FixedActivity):
        raise ValueError("The change command requires a fixed activity.")
    updated = copy.deepcopy(rule)
    if args.time:
        tr = parse_time_range(args.time)
        updated.start_time = tr.start_time
        updated.end_time = tr.end_time
    if args.priority:
        updated.priority = Priority(args.priority.lower())
    if args.days:
        updated.recurrence = RecurrenceRule(
            type=RecurrenceType.WEEKLY,
            weekdays=[d.upper()[:3] for d in args.days],
        )
    elif args.daily:
        updated.recurrence = RecurrenceRule(type=RecurrenceType.DAILY)
    if args.date:
        updated.date = args.date
    return updated
