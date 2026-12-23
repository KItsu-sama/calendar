"""Conflict-safe direct-manipulation operations for Phase 6."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import List, Optional

from ..conflict.conflict import ProposedChange, resolve_conflict_locally
from .domain import (
    Activity,
    ActivityException,
    FixedActivity,
    OccurrenceAction,
    SchedulingPolicy,
    TimeInterval,
)
from .resolver import Interval, ScheduleResolver, day_code_for, recurrence_dates
from .storage import CalendarState


class OperationError(ValueError):
    """A requested state change cannot be applied safely."""


def _time_value(day: date, value: str) -> datetime:
    hour, minute = map(int, value.split(":"))
    return datetime.combine(day, datetime.min.time().replace(hour=hour, minute=minute))


def _window_interval(window: TimeInterval, day: date) -> tuple[datetime, datetime]:
    start = _time_value(day, window.start_time)
    end = _window_end(start, window.start_time, window.end_time)
    if end <= start:
        raise OperationError(f"Time range must end after it starts: {window.start_time}-{window.end_time}.")
    return start, end


def _window_end(start: datetime, start_time: str, end_time: str) -> datetime:
    e_h, e_m = map(int, end_time.split(":"))
    end = start.replace(hour=e_h, minute=e_m)
    s_h, s_m = map(int, start_time.split(":"))
    if (e_h, e_m) <= (s_h, s_m):
        end += timedelta(days=1)
    return end

def has_concrete_time(activity: Activity) -> bool:
    return isinstance(activity, FixedActivity)


_has_concrete_time = has_concrete_time  # backwards-compatible alias


def window_for(activity: FixedActivity, day: date) -> Optional[TimeInterval]:
    """The window that applies on `day`: per-weekday window first, else fixed_interval."""
    return activity.day_time_windows.get(day_code_for(day)) or TimeInterval(
        activity.start_time,
        activity.end_time,
    )


def _rule_occurs(activity: FixedActivity, target: date) -> bool:
    if activity.date:
        return activity.date == target.isoformat()
    if activity.recurrence:
        return any(
            item == target
            for item in recurrence_dates(
                activity.recurrence,
                target,
                target,
                target,
            )
        )
    return False


def first_occurrence(
    rule: FixedActivity, reference_date: date, requested_date: Optional[date] = None
) -> date:
    """Find the requested or next occurrence within a deterministic one-year horizon."""
    if requested_date is not None:
        if not _rule_occurs(rule, requested_date):
            raise OperationError(f"'{rule.name}' does not occur on {requested_date.isoformat()}.")
        return requested_date
    for offset in range(367):
        candidate = reference_date + timedelta(days=offset)
        if _rule_occurs(rule, candidate):
            return candidate
    raise OperationError(f"Could not find an occurrence of '{rule.name}' within one year.")


def _interval_on(state: CalendarState, activity_id: str, target: date) -> Interval:
    matches = [
        item
        for item in ScheduleResolver(state.document).build_actual_schedule(target, target)
        if item.activity_id == activity_id
    ]
    if len(matches) != 1:
        raise OperationError(
            f"Expected one occurrence of '{activity_id}' on {target.isoformat()}; found {len(matches)}."
        )
    return matches[0]


def _without_instance_exceptions(state: CalendarState, rule_id: str, target: date) -> None:
    target_text = target.isoformat()
    state.document.exceptions = [
        item
        for item in state.exceptions
        if not (
            item.target_activity_id == rule_id
            and item.occurrence_date == target_text
        )
    ]


def is_protected(activity: Activity) -> bool:
    """Whether the rule is immovable by automatic schedule resolution.

    Priority describes importance; flexibility describes whether an activity
    may move. A CRITICAL flexible activity remains movable, but should still be
    considered important by scheduling policy.
    """
    if isinstance(activity, FixedActivity):
        return activity.scheduling_policy == SchedulingPolicy.FIXED
    return False


def _validate_rule_constraints(activity: FixedActivity, start: datetime, end: datetime) -> None:
    allowed_days = activity.availability.allowed_days
    if allowed_days and day_code_for(start.date()) not in allowed_days:
        raise OperationError(f"'{activity.id}' is not allowed on {day_code_for(start.date())}.")
    windows = activity.availability.allowed_windows
    if windows and not any(
        _time_value(start.date(), window.start_time) <= start
        and end <= _time_value(start.date(), window.end_time)
        for window in windows
    ):
        raise OperationError(        f"New time for '{activity.id}' falls outside its allowed windows.")
    if activity.deadline and end > datetime.fromisoformat(activity.deadline):
        raise OperationError(f"New time for '{activity.id}' violates its deadline.")


def _validate_reschedule(
    rule: FixedActivity,
    original: Interval,
    start: datetime,
    end: datetime,
    preserve_duration: bool = True,
) -> None:
    if end <= start:
        raise OperationError("A rescheduled activity must end after it starts.")
    if preserve_duration and end - start != original.end - original.start:
        raise OperationError(f"Cannot change the duration of '{rule.id}' implicitly.")
    if start.date() != original.start.date():
        if rule.scheduling_policy == SchedulingPolicy.CHANGEABLE and (
            day_code_for(start.date()) not in rule.move_preferred_days
        ):
            raise OperationError(f"'{rule.id}' cannot move to {day_code_for(start.date())}.")
        # FLEXIBLE activities may move across dates. Their destination is still
        # checked against allowed_days, allowed_windows, and deadline below.
    _validate_rule_constraints(rule, start, end)


def parse_ai_datetime(value: object, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise OperationError(f"'{field_name}' must be a non-null YYYY-MM-DD HH:MM value for this action.")
    try:
        return datetime.strptime(value.replace("T", " "), "%Y-%m-%d %H:%M")
    except ValueError:
        raise OperationError(f"Invalid {field_name} '{value}'; expected YYYY-MM-DD HH:MM.") from None


def _effective_window(rule: FixedActivity, on_date: date, new_time: Optional[TimeInterval]) -> TimeInterval:
    if new_time is not None:
        return new_time
    window = window_for(rule, on_date)
    if window is None:
        raise OperationError(f"'{rule.id}' has no time window for {on_date.isoformat()}.")
    return window


def _assert_no_duplicate_move_destination(
    state: CalendarState, rule_id: str, source_date: date, dest_date: date, window: TimeInterval
) -> None:
    if dest_date.isoformat() == source_date.isoformat():
        return
    start, end = _window_interval(window, dest_date)
    probe_start = dest_date - timedelta(days=1)
    probe_end = dest_date + timedelta(days=1)
    for item in ScheduleResolver(state.document).build_actual_schedule(probe_start, probe_end):
        if item.activity_id != rule_id:
            continue
        # Ignore the very source instance being moved.
        if item.source_date == source_date.isoformat():
            continue
        if item.start == start and item.end == end:
            raise OperationError(
                f"Moving '{rule_id}' to {dest_date.isoformat()} would duplicate an existing occurrence."
            )


@dataclass
class OperationResult:
    state: CalendarState
    status: str
    action: str
    activity_id: str
    conflicts: List[Interval] = field(default_factory=list)
    changes: List[ProposedChange] = field(default_factory=list)
    reason: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "action": self.action,
            "activity_id": self.activity_id,
            "conflicts": [item.to_dict() for item in self.conflicts],
            "changes": [proposed_change_to_dict(item) for item in self.changes],
            "reason": self.reason,
        }


def proposed_change_to_dict(change: ProposedChange) -> dict:
    return {
        "activity_id": change.activity_id,
        "action": change.action,
        "new_start": change.new_start.strftime("%Y-%m-%d %H:%M"),
        "new_end": change.new_end.strftime("%Y-%m-%d %H:%M"),
        "reasoning": change.reasoning,
    }


def _result(
    state: CalendarState,
    status: str,
    action: str,
    activity_id: str,
    local=None,
) -> OperationResult:
    return OperationResult(
        state=state,
        status=status,
        action=action,
        activity_id=activity_id,
        conflicts=list(local.conflicts) if local else [],
        changes=list(local.changes) if local else [],
        reason=local.reason if local else None,
    )


def _apply_one_change(state: CalendarState, change: dict, source_date: date) -> None:
    activity_id = change.get("activity_id")
    action = str(change.get("action", "")).upper()
    if action not in {"MOVE", "SHIFT", "RESCHEDULE", "REMOVE"}:
        raise OperationError(f"Unsupported schedule-change action '{action}'.")
    rule = state.require_activity(str(activity_id))
    if not isinstance(rule, FixedActivity):
        raise OperationError(f"Activity '{activity_id}' is not fixed.")
    original = _interval_on(state, rule.id, source_date)
    if is_protected(rule) and action != "REMOVE":
        raise OperationError(
            f"Fixed activity '{rule.id}' cannot be moved or rescheduled; "
            "cancel its occurrence or remove the rule explicitly."
        )
    if action == "REMOVE":
        if change.get("new_start") is not None or change.get("new_end") is not None:
            raise OperationError("REMOVE changes must have null new_start and new_end.")
        _without_instance_exceptions(state, rule.id, source_date)
        state.add_exception(
            ActivityException(
                id=f"{rule.id}-{source_date.isoformat()}",
                target_activity_id=rule.id,
                occurrence_date=source_date.isoformat(),
                action=OccurrenceAction.CANCEL,
            )
        )
        return

    start = parse_ai_datetime(change.get("new_start"), "new_start")
    end = parse_ai_datetime(change.get("new_end"), "new_end")
    _validate_reschedule(rule, original, start, end)
    _without_instance_exceptions(state, rule.id, source_date)
    if rule.date:
        updated = copy.deepcopy(rule)
        updated.start_time = start.strftime("%H:%M")
        updated.end_time = end.strftime("%H:%M")
        updated.date = start.date().isoformat()
        state.replace_activity(updated.id, updated)
        return
    state.add_exception(
        ActivityException(
            id=f"{rule.id}-{source_date.isoformat()}",
            target_activity_id=rule.id,
            occurrence_date=source_date.isoformat(),
            action=OccurrenceAction.MOVE if start.date() != source_date else OccurrenceAction.CHANGE_TIME,
            replacement_date=start.date().isoformat(),
            replacement_time=TimeInterval(start_time=start.strftime("%H:%M"), end_time=end.strftime("%H:%M")),
        )
    )


def apply_schedule_changes(state: CalendarState, changes, source_date: date) -> CalendarState:
    """Apply validated LLM/manual changes to one requested occurrence date."""
    updated = state.copy()
    for change in changes:
        _apply_one_change(updated, change, source_date)
    return updated


def assert_no_overlaps(state: CalendarState, target_dates) -> None:
    """Reject a candidate state if any requested date contains overlapping intervals."""
    for target in sorted(set(target_dates)):
        intervals = sorted(
            ScheduleResolver(state.document).build_actual_schedule(target, target),
            key=lambda item: item.start,
        )
        for index, left in enumerate(intervals):
            for right in intervals[index + 1 :]:
                if right.start >= left.end:
                    break
                if left.start < right.end and left.end > right.start:
                    raise OperationError(
                        f"Result overlaps '{left.activity_id}' and '{right.activity_id}' "
                        f"on {target.isoformat()}."
                    )


def _as_change_dict(change: ProposedChange) -> dict:
    return proposed_change_to_dict(change)


def _insert_resolved_activity(
    state: CalendarState,
    rule: Activity,
    on_date: date,
    action: str,
) -> OperationResult:
    if not isinstance(rule, FixedActivity):
        candidate = state.copy()
        candidate.add_activity(rule)
        return _result(candidate, "ADDED_UNPLACED", action, rule.id)
    window = window_for(rule, on_date) if has_concrete_time(rule) else None
    if window is None:
        candidate = state.copy()
        candidate.add_activity(rule)
        return _result(candidate, "ADDED_UNPLACED", action, rule.id)
    start, end = _window_interval(window, on_date)
    _validate_rule_constraints(rule, start, end)
    local = resolve_conflict_locally(
        ScheduleResolver(state.document),
        rule,
        on_date,
    )
    if local.status == "REQUIRES_AI":
        return _result(state.copy(), local.status, action, rule.id, local)
    candidate = state.copy()
    if local.changes:
        candidate = apply_schedule_changes(
            candidate, [_as_change_dict(change) for change in local.changes], on_date
        )
    candidate.add_activity(rule)
    affected_dates = [on_date] + [change.new_start.date() for change in local.changes]
    assert_no_overlaps(candidate, affected_dates)
    return _result(candidate, local.status, action, rule.id, local)


def add_activity(
    state: CalendarState,
    rule: Activity,
    reference_date: date,
    target_date: Optional[date] = None,
) -> OperationResult:
    if state.get_activity(rule.id) is not None:
        raise OperationError(f"Activity '{rule.id}' already exists.")
    if isinstance(rule, FixedActivity):
        effective_date = target_date or first_occurrence(rule, reference_date)
    else:
        effective_date = target_date or reference_date
    return _insert_resolved_activity(state, rule, effective_date, "ADD")


def change_activity(
    state: CalendarState,
    updated_rule: Activity,
    reference_date: date,
    target_date: Optional[date] = None,
) -> OperationResult:
    current_rule = state.require_activity(updated_rule.id)
    if isinstance(current_rule, FixedActivity) and current_rule.scheduling_policy == SchedulingPolicy.FIXED:
        raise OperationError(
            f"Fixed activity '{updated_rule.id}' cannot be edited in place; "
            "remove it and add a replacement rule."
        )
    base = state.copy()
    base.remove_activity(updated_rule.id)
    if isinstance(updated_rule, FixedActivity):
        effective_date = first_occurrence(
            updated_rule,
            reference_date,
            target_date,
        )
    else:
        effective_date = target_date or reference_date
    return _insert_resolved_activity(base, updated_rule, effective_date, "CHANGE")


def remove_activity(state: CalendarState, activity_id: str) -> OperationResult:
    candidate = state.copy()
    candidate.remove_activity(activity_id)
    return _result(candidate, "REMOVED", "REMOVE", activity_id)



def create_exception(
    state: CalendarState,
    activity_id: str,
    action: OccurrenceAction,
    source_date: date,
    new_date: Optional[date] = None,
    new_time: Optional[TimeInterval] = None,
) -> OperationResult:
    rule = state.require_activity(activity_id)
    if not isinstance(rule, FixedActivity):
        raise OperationError(f"Activity '{activity_id}' is not fixed.")
    # At most one exception per source instance.
    if any(item.target_activity_id == activity_id and item.occurrence_date == source_date.isoformat() for item in state.exceptions):
        raise OperationError(f"An exception already exists for '{activity_id}' on {source_date.isoformat()}.")

    original = _interval_on(state, activity_id, source_date)
    base = state.copy()
    _without_instance_exceptions(base, activity_id, source_date)

    if action == OccurrenceAction.CANCEL:
        base.add_exception(
            ActivityException(
                id=f"{activity_id}-{source_date.isoformat()}",
                target_activity_id=activity_id,
                occurrence_date=source_date.isoformat(),
                action=OccurrenceAction.CANCEL,
            )
        )
        assert_no_overlaps(base, [source_date])
        return _result(base, "CANCELLED", "CANCEL", activity_id)

    if rule.scheduling_policy == SchedulingPolicy.FIXED:
        raise OperationError(
            f"Fixed activity '{activity_id}' cannot be moved or modified; "
            "only cancellation is allowed."
        )

    target_date = new_date or source_date
    window = _effective_window(rule, source_date, new_time)
    start, end = _window_interval(window, target_date)
    _validate_reschedule(rule, original, start, end, preserve_duration=False)

    # Destination must remain within parent rule validity for moves.
    if action == OccurrenceAction.MOVE or target_date != source_date:
        recurrence = rule.recurrence
        if recurrence and recurrence.start_date and target_date < date.fromisoformat(recurrence.start_date):
            raise OperationError(f"Move destination {target_date.isoformat()} is before '{activity_id}' validity.")
        if recurrence and recurrence.end_date and target_date > date.fromisoformat(recurrence.end_date):
            raise OperationError(f"Move destination {target_date.isoformat()} is after '{activity_id}' validity.")
        _assert_no_duplicate_move_destination(base, activity_id, source_date, target_date, window)

    # Hide the source occurrence while the local solver evaluates the destination.
    temporary = base.copy()
    temporary.add_exception(
        ActivityException(
            id=f"{activity_id}-source",
            target_activity_id=activity_id,
            occurrence_date=source_date.isoformat(),
            action=OccurrenceAction.CANCEL,
        )
    )
    candidate_rule = copy.deepcopy(rule)
    candidate_rule.start_time = window.start_time
    candidate_rule.end_time = window.end_time
    candidate_rule.day_time_windows = {}
    local = resolve_conflict_locally(
        ScheduleResolver(temporary.document),
        candidate_rule,
        target_date,
    )
    if local.status == "REQUIRES_AI":
        return _result(state.copy(), local.status, action.value, activity_id, local)

    candidate = base
    if local.changes:
        candidate = apply_schedule_changes(
            candidate, [_as_change_dict(change) for change in local.changes], source_date
        )
    candidate.add_exception(
        ActivityException(
            id=f"{activity_id}-{source_date.isoformat()}",
            target_activity_id=activity_id,
            occurrence_date=source_date.isoformat(),
            action=OccurrenceAction.CHANGE_TIME if target_date == source_date else OccurrenceAction.MOVE,
            replacement_date=target_date.isoformat(),
            replacement_time=window,
        )
    )
    assert_no_overlaps(candidate, [source_date, target_date])
    return _result(candidate, local.status, action.value, activity_id, local)


def preview_activity(state: CalendarState, rule: Activity, on_date: date) -> OperationResult:
    if not isinstance(rule, FixedActivity):
        return _result(state.copy(), "UNPLACED", "PREVIEW", rule.id)
    if window_for(rule, on_date) is None:
        return _result(state.copy(), "UNPLACED", "PREVIEW", rule.id)
    local = resolve_conflict_locally(ScheduleResolver(state.document), rule, on_date)
    return _result(state.copy(), local.status, "PREVIEW", rule.id, local)


def conflicts_in_schedule(state: CalendarState, start: date, end: date) -> list[dict]:
    intervals = sorted(ScheduleResolver(state.document).build_actual_schedule(start, end), key=lambda item: item.start)
    conflicts = []
    for index, left in enumerate(intervals):
        for right in intervals[index + 1 :]:
            if right.start >= left.end:
                break
            if left.start < right.end and left.end > right.start:
                conflicts.append(
                    {
                        "left": left.to_dict(),
                        "right": right.to_dict(),
                        "overlap_start": max(left.start, right.start).isoformat(),
                        "overlap_end": min(left.end, right.end).isoformat(),
                    }
                )
    return conflicts