"""
Phase 3 — Conflict Detection & Local Solver.

Mirrors the reference `resolve_conflict_locally` from the spec, ported onto
the canonical FixedActivity/ScheduleResolver models:

    - No overlap                                         -> DIRECT_ADD
    - Any overlapping item is FIXED                       -> REQUIRES_AI
    - CHANGEABLE item with a defined move_options
      destination that has room (same time-of-day
      preferred, else first fitting slot)                 -> MOVE (local)
    - FLEXIBLE item with same-day room after the new
      activity is placed                                  -> SHIFT (local)
    - Anything else (OPTIONAL, CHANGEABLE with no usable
      destination, multi-hop reordering, ...)              -> REQUIRES_AI

If ANY conflicting item can't be solved locally, the whole result is
REQUIRES_AI — the engine never partially applies a local fix and leaves the
rest to guesswork.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import List, Optional

from ..core.domain import FixedActivity, SchedulingPolicy, TimeInterval
from ..core.resolver import Interval, ScheduleResolver, day_code_for, next_occurrence


def find_overlapping_intervals(schedule: List[Interval], start: datetime, end: datetime) -> List[Interval]:
    """Strict overlap: touching endpoints (end == start) do not count."""
    return [iv for iv in schedule if iv.start < end and iv.end > start]


@dataclass
class ProposedChange:
    activity_id: str
    action: str  # "MOVE" | "SHIFT"
    new_start: datetime
    new_end: datetime
    reasoning: str = ""


@dataclass
class LocalSolveResult:
    status: str  # "DIRECT_ADD" | "SOLVED_LOCALLY" | "REQUIRES_AI"
    changes: List[ProposedChange] = field(default_factory=list)
    conflicts: List[Interval] = field(default_factory=list)
    reason: Optional[str] = None


def _fixed_window_on(rule: FixedActivity, on_date: date):
    # Same precedence the resolver uses: a per-weekday window wins over the
    # rule-wide fixed_interval.
    window = rule.day_time_windows.get(day_code_for(on_date))
    if window is None:
        window = TimeInterval(rule.start_time, rule.end_time)
    s_h, s_m = map(int, window.start_time.split(":"))
    e_h, e_m = map(int, window.end_time.split(":"))
    start = datetime.combine(on_date, datetime.min.time().replace(hour=s_h, minute=s_m))
    end = datetime.combine(on_date, datetime.min.time().replace(hour=e_h, minute=e_m))
    if (e_h, e_m) <= (s_h, s_m):
        end += timedelta(days=1)
    return start, end


def _first_fitting_slot(free_slots: List[Interval], duration: timedelta) -> Optional[Interval]:
    for slot in free_slots:
        if (slot.end - slot.start) >= duration:
            return slot
    return None


def _slot_contains(free_slots: List[Interval], start: datetime, end: datetime) -> bool:
    return any(slot.start <= start and slot.end >= end for slot in free_slots)


def _free_slots(resolver: ScheduleResolver, day: date, extra_busy: List[Interval]) -> List[Interval]:
    """Free time for `day`, also treating placements already proposed during
    this solve as occupied -- otherwise two relocated items can be handed the
    same slot because each was computed against the unmodified schedule."""
    schedule = resolver.build_actual_schedule(day, day)
    schedule = schedule + [iv for iv in extra_busy if iv.start.date() == day]
    start = datetime.combine(day, datetime.min.time())
    return ScheduleResolver.calculate_free_time(schedule, start, start + timedelta(days=1))


def _try_move_changeable(
    resolver: ScheduleResolver,
    rule: FixedActivity,
    conflict: Interval,
    extra_busy: Optional[List[Interval]] = None,
) -> Optional[ProposedChange]:
    extra_busy = extra_busy or []
    if not rule.move_preferred_days:
        return None
    duration = conflict.end - conflict.start
    for day_code in rule.move_preferred_days:
        target_date = next_occurrence(conflict.start.date() + timedelta(days=1), day_code)
        target_free = _free_slots(resolver, target_date, extra_busy)

        # Prefer keeping the activity's usual time-of-day if it's open there.
        same_time_start = datetime.combine(target_date, conflict.start.time())
        same_time_end = same_time_start + duration
        if _slot_contains(target_free, same_time_start, same_time_end):
            return ProposedChange(
                activity_id=rule.id, action="MOVE",
                new_start=same_time_start, new_end=same_time_end,
                reasoning=f"Moved to allowed {day_code.title()} window (original time available).",
            )

        slot = _first_fitting_slot(target_free, duration)
        if slot:
            return ProposedChange(
                activity_id=rule.id, action="MOVE",
                new_start=slot.start, new_end=slot.start + duration,
                reasoning=f"Moved to allowed {day_code.title()} window (first available slot).",
            )
    return None


def _try_shift_flexible(
    resolver: ScheduleResolver,
    rule: FixedActivity,
    conflict: Interval,
    new_start: datetime,
    new_end: datetime,
    extra_busy: Optional[List[Interval]] = None,
) -> Optional[ProposedChange]:
    on_date = conflict.start.date()
    duration = conflict.end - conflict.start
    day_schedule = resolver.build_actual_schedule(on_date, on_date)
    # Remove the item we're relocating, add the incoming new activity, then
    # see what's left to shift it into.
    remaining = [iv for iv in day_schedule if iv.activity_id != rule.id]
    remaining.append(
        Interval(
            new_start,
            new_end,
            "__new__",
            "New activity",
            new_start.date().isoformat(),
        )
    )
    remaining.extend(iv for iv in (extra_busy or []) if iv.start.date() == on_date)
    day_start = datetime.combine(on_date, datetime.min.time())
    day_end = day_start + timedelta(days=1)
    free_after = ScheduleResolver.calculate_free_time(remaining, day_start, day_end)

    # Only shift forward in the day (never earlier than the activity's own
    # original start) -- reaching back into early-morning/pre-day hours is a
    # judgment call left to the AI escalation path, not the deterministic
    # local solver.
    forward_slots = [s for s in free_after if s.start >= conflict.start]
    slot = _first_fitting_slot(forward_slots, duration)
    if slot:
        return ProposedChange(
            activity_id=rule.id, action="SHIFT",
            new_start=slot.start, new_end=slot.start + duration,
            reasoning="Shifted into same-day free block after the new activity was placed.",
        )
    return None


def resolve_conflict_locally(
    resolver: ScheduleResolver,
    new_rule: FixedActivity,
    on_date: date,
) -> LocalSolveResult:
    new_start, new_end = _fixed_window_on(new_rule, on_date)
    if new_start is None:
        raise ValueError("resolve_conflict_locally requires a new_rule with a concrete fixed_interval.")

    day_schedule = resolver.build_actual_schedule(on_date, on_date)
    activities = {
        item.id: item
        for item in resolver.document.activities
    }
    conflicts = [
        iv for iv in find_overlapping_intervals(day_schedule, new_start, new_end)
        if not (
            iv.activity_id == new_rule.id
            or (
                iv.activity_id in activities
                and activities[iv.activity_id].name == new_rule.name
            )
        )
    ]

    if not conflicts:
        return LocalSolveResult(status="DIRECT_ADD")

    def _protected(activity_id: str) -> bool:
        activity = activities.get(activity_id)
        return (
            isinstance(activity, FixedActivity)
            and activity.scheduling_policy == SchedulingPolicy.FIXED
        )

    protected_conflict = next(
        (
            item
            for item in conflicts
            if _protected(item.activity_id)
        ),
        None,
    )
    if protected_conflict is not None:
        protection = "FIXED"
        return LocalSolveResult(
            status="REQUIRES_AI",
            conflicts=conflicts,
            reason=f"Conflict with {protection} item",
        )

    changes: List[ProposedChange] = []
    placed: List[Interval] = []  # slots already claimed by earlier changes in this solve
    for conflict in conflicts:
        rule = activities.get(conflict.activity_id)
        if rule is None or not isinstance(rule, FixedActivity):
            return LocalSolveResult(status="REQUIRES_AI", conflicts=conflicts, reason=f"Unknown activity '{conflict.activity_id}'")

        if rule.scheduling_policy == SchedulingPolicy.CHANGEABLE:
            change = _try_move_changeable(resolver, rule, conflict, placed)
            if change is None:
                return LocalSolveResult(
                    status="REQUIRES_AI", conflicts=conflicts,
                    reason=f"No space on any allowed destination day for '{rule.id}'",
                )
            changes.append(change)
            placed.append(
                Interval(
                    change.new_start,
                    change.new_end,
                    change.activity_id,
                    rule.name,
                    change.new_start.date().isoformat(),
                )
            )
        elif rule.scheduling_policy == SchedulingPolicy.FLEXIBLE:
            change = _try_shift_flexible(resolver, rule, conflict, new_start, new_end, placed)
            if change is None:
                return LocalSolveResult(
                    status="REQUIRES_AI", conflicts=conflicts,
                    reason=f"No same-day space to shift FLEXIBLE activity '{rule.id}'",
                )
            changes.append(change)
            placed.append(
                Interval(
                    change.new_start,
                    change.new_end,
                    change.activity_id,
                    rule.name,
                    change.new_start.date().isoformat(),
                )
            )
        else:
            return LocalSolveResult(
                status="REQUIRES_AI", conflicts=conflicts,
                reason=f"'{rule.id}' ({rule.scheduling_policy.value}) requires dropping or multi-hop reordering",
            )

    return LocalSolveResult(status="SOLVED_LOCALLY", changes=changes, conflicts=conflicts)
