"""Argument parsers and command detection for the v2 CLI."""

from __future__ import annotations

import argparse
import json
from datetime import date

from ..core.v2_storage import CalendarState, StorageError as V2StorageError

V2_COMMANDS = {"data", "rule", "exception", "schedule", "analyze"}
V2_GLOBAL_OPTIONS = {"--load", "--save", "--reference-date"}


def _v2_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python main.py")
    parser.add_argument("--load", help="Calendar JSON to load")
    parser.add_argument("--save", help="Calendar JSON to save")
    parser.add_argument(
        "--reference-date",
        default=date.today().isoformat(),
        help="Anchor date (YYYY-MM-DD) for the schedule window.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    data = commands.add_parser("data")
    data_commands = data.add_subparsers(dest="data_command", required=True)
    data_commands.add_parser("validate")

    rule = commands.add_parser("rule")
    rule_commands = rule.add_subparsers(dest="rule_command", required=True)
    rule_commands.add_parser("list")
    rule_add = rule_commands.add_parser("add")
    rule_add.add_argument("--json", required=True, help="Activity JSON")

    exception = commands.add_parser("exception")
    exception_commands = exception.add_subparsers(dest="exception_command", required=True)
    exception_add = exception_commands.add_parser("add")
    exception_add.add_argument("--json", required=True, help="Exception JSON")

    schedule = commands.add_parser("schedule")
    schedule_commands = schedule.add_subparsers(dest="schedule_command", required=True)
    schedule_show = schedule_commands.add_parser("show")
    schedule_show.add_argument("--start", required=True, help="Start date (YYYY-MM-DD).")
    schedule_show.add_argument("--end", required=True, help="End date (YYYY-MM-DD).")
    schedule_commands.add_parser("generate")

    analyze = commands.add_parser("analyze")
    analyze_commands = analyze.add_subparsers(dest="analyze_command", required=True)
    analyze_commands.add_parser("conflicts")
    analyze_commands.add_parser("quota")
    return parser


def _v2_command_index(argv: list[str]) -> int | None:
    """Return the index of the first v2 command token, or None when argv is not a v2 command."""
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--debug":
            index += 1
            continue
        if token in V2_GLOBAL_OPTIONS:
            if index + 1 >= len(argv):
                return None
            index += 2
            continue
        if any(token.startswith(option + "=") for option in V2_GLOBAL_OPTIONS):
            index += 1
            continue
        if token.startswith("-"):
            if token in {"--help", "-h"}:
                return index
            return None
        return index if token in V2_COMMANDS else None
    return None


def _v2_load(args: argparse.Namespace) -> CalendarState:
    if args.load:
        return CalendarState.load(args.load)
    return CalendarState()


def _v2_save(state: CalendarState, args: argparse.Namespace) -> None:
    if args.save:
        state.save(args.save)


def _v2_parse_json(value: str) -> dict:
    try:
        return json.loads(value)
    except json.JSONDecodeError as error:
        raise V2StorageError(f"Invalid JSON: {error}") from None


def _v2_parse_date(value: str) -> date:
    return date.fromisoformat(value)
