"""Commands that modify calendar state for the v2 CLI."""

from __future__ import annotations

import argparse

from ..core.domain import activity_from_dict, exception_from_dict
from .arguments import _v2_load, _v2_parse_json, _v2_save
from .output import _print_json


def _run_v2_mutation(args: argparse.Namespace) -> int:
    state = _v2_load(args)

    if args.command == "rule" and args.rule_command == "add":
        activity = activity_from_dict(_v2_parse_json(args.json))
        state.add_activity(activity)
        _v2_save(state, args)
        _print_json(activity.to_dict())
        return 0

    if args.command == "exception" and args.exception_command == "add":
        exception = exception_from_dict(_v2_parse_json(args.json))
        state.add_exception(exception)
        _v2_save(state, args)
        _print_json(exception.to_dict())
        return 0

    raise ValueError(f"Unknown v2 command: {args.command}")
