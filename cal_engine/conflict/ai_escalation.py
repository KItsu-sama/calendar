"""
Phase 4 — AI Escalation Pipeline.

Used only when Phase 3's local solver returns REQUIRES_AI. The LLM is
always given the full scheduling context (never a minimal "move Math"
prompt), and its response is always validated against a strict JSON
schema before it's trusted -- a malformed response gets one repair
attempt, then a clear error, never a silent guess.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import List, Optional, Protocol, Sequence

from jsonschema import validate as _jsonschema_validate
from jsonschema.exceptions import ValidationError as _SchemaValidationError

from .conflict import LocalSolveResult
from ..core.domain import (
    Activity,
    FixedActivity,
    FlexibleActivity,
)
from ..core.resolver import Interval, ScheduleResolver

# ---------------------------------------------------------------------------
# 1. Prompt construction
# ---------------------------------------------------------------------------

_RULES_AND_HIERARCHY = """\
[SCHEDULING RULES & HIERARCHY]
1. FIXED/CRITICAL activities MUST NOT be moved or removed under any circumstances.
2. CHANGEABLE activities may be moved ONLY to their explicit allowed destinations.
3. FLEXIBLE activities can be shifted into any contiguous FREE time block that satisfies their minimum duration.
4. OPTIONAL activities should be compressed or deleted if space is constrained.
5. Absolute respect for task deadlines.
6. UNALLOCATED TIME means no scheduled activity is recorded in that interval.
   It does not confirm that the user is available. Do not assume sleep,
   meals, commuting, chores, or rest can be displaced unless the calendar
   provides enough information to make that judgment."""

_OUTPUT_FORMAT = """\
[REQUIRED OUTPUT FORMAT]
Return a JSON structure matching this exact layout:

{
  "proposed_schedule_changes": [
    {
      "activity_id": "string",
      "action": "MOVE | SHIFT | REMOVE | RESCHEDULE",
      "new_start": "YYYY-MM-DD HH:MM or null",
      "new_end": "YYYY-MM-DD HH:MM or null",
      "reasoning": "Short explicit justification"
    }
  ],
  "unscheduled_items": ["string"],
  "conflict_summary": "Summary of resolution strategy",
  "trade_off_explanation": "Clear text explaining trade-offs made to the user"
}"""


def _format_schedule_matrix(resolver: ScheduleResolver, start_date: date, end_date: date) -> str:
    lines = []
    current = start_date
    while current <= end_date:
        lines.append(f"{current.strftime('%A').upper()} ({current.isoformat()})")
        day_schedule = resolver.build_actual_schedule(current, current)
        day_start = datetime.combine(current, datetime.min.time())
        day_end = day_start + timedelta(days=1)
        free = ScheduleResolver.calculate_free_time(day_schedule, day_start, day_end)

        entries: List[Interval] = sorted(day_schedule + free, key=lambda i: i.start)
        activities = {
            item.id: item
            for item in resolver.document.activities
        }
        for entry in entries:
            start_s, end_s = entry.start.strftime("%H:%M"), entry.end.strftime("%H:%M")
            if entry.activity_id == "FREE":
                lines.append(
                    f"- {start_s} - {end_s} | UNALLOCATED TIME "
                    "(availability unknown)"
                )
            else:
                activity = activities.get(entry.activity_id)
                flex = (
                    activity.scheduling_policy.value
                    if isinstance(activity, FixedActivity)
                    else activity.scheduling_policy.value
                    if isinstance(activity, FlexibleActivity)
                    else "?"
                )
                prio = (
                    activity.priority.value
                    if isinstance(activity, (FixedActivity, FlexibleActivity))
                    else "?"
                )
                lines.append(f"- {start_s} - {end_s} | {entry.name} [{flex} | Priority: {prio}]")
        lines.append("")
        current += timedelta(days=1)
    return "\n".join(lines).rstrip()


def _format_task_pool(task_pool: Sequence[Activity]) -> str:
    if not task_pool:
        return "(none)"
    lines = []
    for idx, task in enumerate(task_pool, start=1):
        if not isinstance(task, FlexibleActivity):
            continue
        duration_bits = [
            f"min {task.quota.min}m",
            f"max {task.quota.max}m",
        ]
        lines.append(f"{idx}. {task.name}")
        lines.append(f"   - ID: {task.id}")
        if duration_bits:
            lines.append(f"   - Duration: {', '.join(duration_bits)}")
        lines.append(f"   - Policy: {task.scheduling_policy.value}")
        if task.deadline:
            lines.append(f"   - Deadline: {task.deadline}")
        lines.append(f"   - Priority: {task.priority.value}")
        if task.availability.allowed_windows:
            windows = ", ".join(
                f"{w.start_time}-{w.end_time}"
                for w in task.availability.allowed_windows
            )
            lines.append(f"   - Allowed Windows: {windows}")
        lines.append("")
    return "\n".join(lines).rstrip()


def _format_conflict_analysis(
    conflicts: List[Interval],
    resolver: ScheduleResolver,
) -> str:
    if not conflicts:
        return "(none)"
    lines = ["Direct overlap detected with:"]
    activities = {
        item.id: item
        for item in resolver.document.activities
    }
    for c in conflicts:
        activity = activities.get(c.activity_id)
        flex = (
            activity.scheduling_policy.value
            if isinstance(activity, (FixedActivity, FlexibleActivity))
            else "?"
        )
        lines.append(f"- {c.name} ({c.start.strftime('%H:%M')} - {c.end.strftime('%H:%M')}) [{flex}]")
    return "\n".join(lines)


def build_conflict_prompt(
    resolver: ScheduleResolver,
    new_rule: FixedActivity,
    on_date: date,
    conflicts: List[Interval],
    task_pool: Optional[Sequence[Activity]] = None,
    window_days: int = 7,
) -> str:
    """Assemble the full deterministic escalation prompt (never a minimal
    'move X' prompt -- always the whole schedule + task pool + rules)."""
    task_pool = task_pool or []
    window_start = on_date
    window_end = on_date + timedelta(days=window_days - 1)

    day_window = new_rule.day_time_windows.get(
        on_date.strftime("%a").upper()[:3]
    )
    new_time_str = (
        f"{day_window.start_time} - {day_window.end_time}"
        if day_window
        else f"{new_rule.start_time} - {new_rule.end_time}"
    )

    parts = [
        "=" * 80,
        "CALENDAR CONSTRAINTS ENGINE - CONFLICT RESOLUTION REQUEST",
        "=" * 80,
        "",
        "[SYSTEM CONTEXT]",
        "The user is attempting to add a new activity that causes a schedule conflict",
        "that cannot be resolved deterministically. You are an expert execution coach",
        "and schedule optimizer.",
        "",
        "[CURRENT SCHEDULE MATRIX - TARGET WINDOW]",
        f"Period: {window_start.isoformat()} to {window_end.isoformat()}",
        "",
        _format_schedule_matrix(resolver, window_start, window_end),
        "",
        "[TASK POOL / UNPLACED TODOs]",
        _format_task_pool(task_pool),
        "",
        "[NEW PROPOSED ACTIVITY]",
        f"- Name: {new_rule.name}",
        f"- Requested Window: {on_date.strftime('%A')} {new_time_str}",
        f"- Policy: {new_rule.scheduling_policy.value}",
        f"- Priority: {new_rule.priority.value}",
        "",
        "[CONFLICT ANALYSIS]",
        _format_conflict_analysis(conflicts, resolver),
        "",
        _RULES_AND_HIERARCHY,
        "",
        _OUTPUT_FORMAT,
        "=" * 69,
    ]
    return "\n".join(parts)


def build_schedule_review_prompt(
    resolver: ScheduleResolver,
    rules: List[Activity],
    exceptions: list,
    reference_date: date,
) -> str:
    """Build a whole-calendar AI review prompt for the smallest useful window."""
    has_dated_items = any(
        isinstance(rule, FixedActivity) and rule.date
        for rule in rules
    )
    use_month_window = has_dated_items or bool(exceptions)

    if use_month_window:
        start = reference_date
        end = start + timedelta(days=29)
        period = "30-day planning window"
    else:
        start = reference_date - timedelta(days=reference_date.weekday())
        end = start + timedelta(days=6)
        period = "weekly repeating cycle"

    schedule = sorted(
        resolver.build_actual_schedule(start, end),
        key=lambda item: item.start,
    )

    conflicts = []
    for index, left in enumerate(schedule):
        for right in schedule[index + 1:]:
            if right.start >= left.end:
                break
            if left.start < right.end and left.end > right.start:
                conflicts.append(
                    f"- {left.start.date()} "
                    f"{left.start:%H:%M}-{left.end:%H:%M}: "
                    f"{left.name} [{left.activity_id}] overlaps "
                    f"{right.name} [{right.activity_id}] "
                    f"({max(left.start, right.start):%H:%M}-"
                    f"{min(left.end, right.end):%H:%M})"
                )

    unplaced = [
        rule for rule in rules
        if isinstance(rule, FlexibleActivity)
    ]

    rules_text = (
        json.dumps(
            [rule.to_dict() for rule in rules],
            indent=2,
            ensure_ascii=False,
        )
        if rules else "(no activities defined)"
    )
    exceptions_text = (
        json.dumps(
            [item.to_dict() for item in exceptions],
            indent=2,
            ensure_ascii=False,
        )
        if exceptions else "(none)"
    )

    parts = [
        "=" * 80,
        "CALENDAR CONSTRAINTS ENGINE - WHOLE SCHEDULE REVIEW",
        "=" * 80,
        "",
        "[SYSTEM CONTEXT]",
        "Review the complete calendar and recommend a practical schedule.",
        "Use the engine's schedule, free time, conflicts, rules, and exceptions.",
        "Do not invent missing facts.",
        "",
        "[REVIEW WINDOW]",
        f"Type: {period}",
        f"Period: {start.isoformat()} to {end.isoformat()}",
        "",
        "[CURRENT SCHEDULE MATRIX - ACTIVITIES AND FREE TIME]",
        _format_schedule_matrix(resolver, start, end),
        "",
        "[DETECTED OVERLAPS]",
        "\n".join(conflicts) if conflicts else "(none detected)",
        "",
        "[ALL ACTIVITY RULES - SOURCE OF TRUTH]",
        rules_text,
        "",
        "[UNPLACED TASK POOL]",
        _format_task_pool(unplaced),
        "",
        "[CALENDAR EXCEPTIONS]",
        exceptions_text,
        "",
        _RULES_AND_HIERARCHY,
        "",
        "[REVIEW INSTRUCTIONS]",
        "1. Identify conflicts, overloaded days, and unmet constraints.",
        "2. Find useful ways to organize free time and unplaced tasks.",
        "3. Preserve fixed/critical activities and deadlines.",
        "4. Respect allowed days and time windows.",
        "5. Explain trade-offs and list tasks that cannot be scheduled.",
        "6. If no changes are needed, explain why.",
        "7. Treat every recommendation as a proposal requiring validation.",
        "",
        _OUTPUT_FORMAT,
        "=" * 80,
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 2. Response schema + strict parsing
# ---------------------------------------------------------------------------

AI_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "proposed_schedule_changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "activity_id": {"type": "string"},
                    "action": {"type": "string", "enum": ["MOVE", "SHIFT", "REMOVE", "RESCHEDULE"]},
                    "new_start": {"type": ["string", "null"]},
                    "new_end": {"type": ["string", "null"]},
                    "reasoning": {"type": "string"},
                },
                "required": ["activity_id", "action", "reasoning"],
            },
        },
        "unscheduled_items": {"type": "array", "items": {"type": "string"}},
        "conflict_summary": {"type": "string"},
        "trade_off_explanation": {"type": "string"},
    },
    "required": [
        "proposed_schedule_changes",
        "unscheduled_items",
        "conflict_summary",
        "trade_off_explanation",
    ],
}

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class LLMResponseError(ValueError):
    """Raised when the LLM's response is not valid JSON matching AI_RESPONSE_SCHEMA."""


def _strip_fences(raw: str) -> str:
    return _FENCE_RE.sub("", raw.strip()).strip()


def parse_llm_response(raw_text: str) -> dict:
    cleaned = _strip_fences(raw_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise LLMResponseError(f"LLM response was not valid JSON: {e}") from None
    try:
        _jsonschema_validate(instance=data, schema=AI_RESPONSE_SCHEMA)
    except _SchemaValidationError as e:
        raise LLMResponseError(f"LLM response did not match the required schema: {e.message}") from None
    return data


# ---------------------------------------------------------------------------
# 3. LLM client protocol + escalation orchestration
# ---------------------------------------------------------------------------

class LLMClient(Protocol):
    def complete(self, prompt: str) -> str: ...


class MockLLMClient:
    """Test/dev double: returns a fixed canned response regardless of prompt."""

    def __init__(self, canned_response: str):
        self.canned_response = canned_response
        self.prompts_received: List[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts_received.append(prompt)
        return self.canned_response


@dataclass
class AIEscalationResult:
    prompt: str
    raw_response: str
    parsed_response: dict


def escalate_to_ai(
    resolver: ScheduleResolver,
    new_rule: FixedActivity,
    on_date: date,
    local_result: LocalSolveResult,
    llm_client: LLMClient,
    task_pool: Optional[Sequence[Activity]] = None,
    window_days: int = 7,
    max_repair_attempts: int = 1,
) -> AIEscalationResult:
    """Build the full context prompt, call the LLM, and strictly validate
    the response -- with one repair attempt on a malformed reply before
    giving up with a clear error."""
    if local_result.status != "REQUIRES_AI":
        raise ValueError("escalate_to_ai should only be called when the local solver returns REQUIRES_AI.")

    prompt = build_conflict_prompt(
        resolver, new_rule, on_date, local_result.conflicts, task_pool=task_pool, window_days=window_days
    )

    raw = llm_client.complete(prompt)
    attempts = 0
    last_error: Optional[LLMResponseError] = None
    while True:
        try:
            parsed = parse_llm_response(raw)
            return AIEscalationResult(prompt=prompt, raw_response=raw, parsed_response=parsed)
        except LLMResponseError as e:
            last_error = e
            attempts += 1
            if attempts > max_repair_attempts:
                raise LLMResponseError(
                    f"LLM response invalid after {attempts} attempt(s): {e}"
                ) from None
            repair_prompt = (
                prompt
                + "\n\n[REPAIR REQUEST]\nYour previous response was invalid: "
                + str(e)
                + "\nReturn ONLY the corrected JSON object, matching the required schema exactly."
            )
            raw = llm_client.complete(repair_prompt)
