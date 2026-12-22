"""Command routing for the v2 CLI."""

from __future__ import annotations

from .arguments import MUTATION_SUBCOMMANDS, _v2_command_index, _v2_parser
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
        sub_command = getattr(args, f"{args.command}_command", None)
        if (args.command, sub_command) in MUTATION_SUBCOMMANDS:
            return _run_v2_mutation(args)
        return _run_v2_query(args)
    except (KeyError, TypeError, ValueError) as error:
        _print_json_error({"error": str(error)})
        return 2


def _execute_command(argv: list[str]) -> int:
    if "--gui" in argv:
        from ..ui.unified_gui import main as gui_main

        gui_main()
        return 0

    if _v2_command_index(argv) is not None:
        return _run_v2(argv)

    raise CLIError(
        "No v2 command given. Use: data, activity, rule, exception, schedule, "
        "analyze, time, assistant, automation, debug, or test. "
        "Add --gui to open the desktop calendar."
    )
