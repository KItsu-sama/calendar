"""Command routing for the v2 CLI."""

from __future__ import annotations

from .arguments import _v2_command_index, _v2_parser
from .errors import CLIError
from .mutations import _run_v2_mutation
from .output import _print_json_error
from .queries import _run_v2_query


def _run_v2(argv: list[str]) -> int:
    filtered = [token for token in argv if token != "--debug"]
    try:
        args = _v2_parser().parse_args(filtered)
    except SystemExit as error:
        return int(error.code or 0)

    try:
        if args.command == "rule" and getattr(args, "rule_command", None) == "add":
            return _run_v2_mutation(args)
        if args.command == "exception":
            return _run_v2_mutation(args)
        return _run_v2_query(args)
    except (KeyError, TypeError, ValueError) as error:
        _print_json_error({"error": str(error)})
        return 2


def _execute_command(argv: list[str]) -> int:
    if _v2_command_index(argv) is not None:
        return _run_v2(argv)

    raise CLIError("No v2 command given. Use: data, rule, exception, schedule, or analyze.")
