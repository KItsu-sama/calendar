# Commands that modify calendar state

import copy
from pathlib import Path
from typing import Optional
from datetime import date, timedelta

from ..scheduling.change_log import log_change
from ..scheduling.duration import parse_duration_minutes
from ..core.models import (
    ActivityRule,
    ExceptionAction,
    Flexibility,
    MoveOptions,
    Priority,
    Recurrence,
    RecurrenceType,
)
from ..core.operations import (
    OperationResult,
    add_activity,
    change_activity,
    create_exception,
    remove_activity,
)
from ..core.parser import parse_day_date, parse_dm_date, parse_time_range
from ..core.storage import CalendarState

from .arguments import (
    _activity_from_tokens,
    _direct_parser,
    _parse_add_rules,
    _parse_cli_date,
    _source_date,
)
from .errors import CLIError
from .output import _print_json

def _default_changes_path() -> Path:
    """Change log lives next to the default calendar in data/."""
    return Path("data/cal_changes.jsonl")


def _complete(result, save_path: Optional[str]) -> int:
    _print_json(result.to_dict())

    if result.status == "REQUIRES_AI":
        return 2

    if save_path:
        result.state.save(save_path)

    log_change(
        result.action,
        activities=[result.activity_id],
        details=f"status={result.status}",
        log_path=_default_changes_path(),
    )

    return 0


def _ensure_group(group_id: str) -> None:
    from ..groups.group_schedule import load_config, save_config

    path = Path("data/groups_schedules.json")
    config = load_config(path) if path.is_file() else {"version": 2, "groups": [], "timetables": []}
    groups = config.setdefault("groups", [])
    if not any(str(group.get("id", "")) == group_id for group in groups):
        groups.append({"id": group_id, "name": group_id, "description": ""})
        save_config(config, path)


def _complete_add_many(
    results: list[OperationResult],
    state: CalendarState,
    save_path: Optional[str],
) -> int:
    _print_json(
        {
            "status": "ADDED",
            "action": "ADD",
            "activity_ids": [result.activity_id for result in results],
            "results": [result.to_dict() for result in results],
        }
    )
    if save_path:
        state.save(save_path)
    log_change(
        "ADD",
        activities=[result.activity_id for result in results],
        details=f"status=ADDED count={len(results)}",
        log_path=_default_changes_path(),
    )
    return 0


def _run_mutation(
    action: str,
    tokens: list[str],
    state: CalendarState,
    reference: date,
    save_path: Optional[str],
) -> int:
    if action == "--add":
        if not tokens:
            raise CLIError("--add requires an activity command.")
        rules, group = _parse_add_rules(tokens, reference)
        if group:
            _ensure_group(group)
        if len(rules) == 1:
            return _complete(add_activity(state, rules[0], reference), save_path)
        candidate = state
        results = []
        for rule in rules:
            result = add_activity(candidate, rule, reference)
            if result.status == "REQUIRES_AI":
                failure = OperationResult(
                    state=state,
                    status=result.status,
                    action="ADD",
                    activity_id=rule.id,
                    conflicts=result.conflicts,
                    changes=result.changes,
                    reason=result.reason,
                )
                return _complete(failure, save_path)
            results.append(result)
            candidate = result.state
        return _complete_add_many(results, candidate, save_path)

    args = _direct_parser(action).parse_args(tokens)
    source = _source_date(state, args, reference) if action in {"--move", "--cancel", "--exception"} else None
    if action == "--remove":
        return _complete(remove_activity(state, args.name), save_path)
    if action == "--change":
        original = state.require_rule(args.name)
        updated = _updated_rule(original, args, reference)
        target = _parse_cli_date(args.date, reference) if args.date else None
        return _complete(change_activity(state, updated, reference, target), save_path)
    if action == "--move":
        destination = parse_day_date(args.to, source)
        return _complete(
            create_exception(state, args.name, ExceptionAction.MOVE, source, destination),
            save_path,
        )
    if action == "--cancel":
        return _complete(
            create_exception(state, args.name, ExceptionAction.CANCEL, source), save_path
        )

    if args.cancel and args.destination:
        raise CLIError("--exception cannot combine --cancel and --move DAY.")
    if args.cancel:
        if args.time:
            raise CLIError("--exception --cancel cannot include --time.")
        return _complete(
            create_exception(state, args.name, ExceptionAction.CANCEL, source), save_path
        )
    if args.destination:
        destination = parse_day_date(args.destination, source)
        action = ExceptionAction.MOVE
    else:
        if not args.time:
            raise CLIError("--exception requires --move DAY or --time HH:MM-HH:MM.")
        destination = source
        action = ExceptionAction.MODIFY
    window = parse_time_range(args.time) if args.time else None
    return _complete(
        create_exception(
            state, args.name, action, source, destination, window
        ),
        save_path,
    )

def _updated_rule(original: ActivityRule, args, reference: date) -> ActivityRule:
    updated = copy.deepcopy(original)
    changed = False
    if args.time:
        updated.time_constraints.fixed_interval = parse_time_range(args.time)
        changed = True
    if args.duration:
        minutes = parse_duration_minutes(args.duration)
        updated.time_constraints.min_duration_minutes = minutes
        updated.time_constraints.max_duration_minutes = minutes
        changed = True
    if args.min:
        updated.time_constraints.min_duration_minutes = parse_duration_minutes(args.min)
        changed = True
    if args.max:
        updated.time_constraints.max_duration_minutes = parse_duration_minutes(args.max)
        changed = True
    if args.between:
        updated.time_constraints.allowed_windows = [parse_time_range(args.between)]
        changed = True
    if args.due:
        due_day = parse_day_date(args.due[0], reference)
        due_time = parse_time_range(f"{args.due[1]}-23:59").start_time
        updated.time_constraints.deadline = f"{due_day.isoformat()}T{due_time}:00"
        changed = True
    if args.daily and args.days:
        raise CLIError("--change cannot combine --daily and --days.")
    if args.daily:
        updated.recurrence = Recurrence(type=RecurrenceType.DAILY)
        changed = True
    if args.days:
        updated.recurrence = Recurrence(
            type=RecurrenceType.WEEKLY,
            days_of_week=[parse_day_date(day, reference).strftime("%a").upper() for day in args.days],
        )
        changed = True
    if args.until:
        updated.recurrence.valid_until = parse_dm_date(args.until, reference).isoformat()
        changed = True
    if args.changeable and args.flexible:
        raise CLIError("--change cannot combine --changeable and --flexible.")
    if args.changeable:
        updated.flexibility = Flexibility.CHANGEABLE
        changed = True
    if args.flexible:
        updated.flexibility = Flexibility.FLEXIBLE
        changed = True
    if args.priority:
        try:
            updated.priority = Priority(args.priority.upper())
        except ValueError:
            raise CLIError(f"Invalid priority '{args.priority}'.") from None
        changed = True
    if args.move_to:
        updated.move_options = MoveOptions(
            preferred_days=[parse_day_date(args.move_to, reference).strftime("%a").upper()]
        )
        changed = True
    if not changed:
        raise CLIError("--change requires at least one field to update.")
    return updated