"""Read-only commands for the v2 CLI."""

from __future__ import annotations

import argparse
from datetime import date

from ..core.domain import ActivityType
from ..core.scheduler import allocate_flexible, fixed_conflicts
from ..core.v2_resolver import ScheduleResolver
from .arguments import _v2_load, _v2_parse_date
from .output import _print_json


def _run_v2_query(args: argparse.Namespace) -> int:
    state = _v2_load(args)

    if args.command == "data" and args.data_command == "validate":
        _print_json(state.to_dict())
        return 0

    if args.command == "rule" and args.rule_command == "list":
        _print_json([item.to_dict() for item in state.activities])
        return 0

    start = _v2_parse_date(getattr(args, "start", None) or args.reference_date)
    end = _v2_parse_date(getattr(args, "end", None) or args.reference_date)

    resolver = ScheduleResolver(state.document)

    if args.command == "schedule" and args.schedule_command == "show":
        schedule = resolver.build_actual_schedule(start, end)
        _print_json([item.to_dict() for item in schedule])
        return 0

    if args.command == "schedule" and args.schedule_command == "generate":
        fixed = resolver.build_actual_schedule(start, end)
        flexible = [
            item
            for item in state.activities
            if item.type == ActivityType.FLEXIBLE
        ]
        sessions, feasibility = allocate_flexible(flexible, fixed, start, end)
        _print_json(
            {
                "sessions": [item.to_dict() for item in sessions],
                "feasibility": feasibility.to_dict(),
            }
        )
        return 0

    if args.command == "analyze" and args.analyze_command == "conflicts":
        schedule = resolver.build_actual_schedule(start, end)
        _print_json(fixed_conflicts(schedule))
        return 0

    if args.command == "analyze" and args.analyze_command == "quota":
        fixed = resolver.build_actual_schedule(start, end)
        flexible = [
            item
            for item in state.activities
            if item.type == ActivityType.FLEXIBLE
        ]
        _, feasibility = allocate_flexible(flexible, fixed, start, end)
        _print_json(feasibility.to_dict())
        return 0

    raise ValueError(f"Unknown v2 command: {args.command}")
