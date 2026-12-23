"""Argument parsers and command detection for the v2 CLI.

Command surface (each subcommand has one distinct responsibility):

activity   add | list | get | edit | remove | complete      # activity instances
rule       list | check | explain                            # scheduling constraints
exception  add | list | get | remove                          # occurrence overrides
schedule   show | generate | preview | apply | optimize | reschedule | compare
analyze    conflicts | feasibility | quota | workload | availability | balance | deadlines | violations | report
time       available | occupied | remaining | aggregate | estimate | distribute
data       validate | inspect | export | import | backup | restore | migrate
assistant  ask | plan | review | explain | suggest | propose
automation add | list | enable | disable | remove
debug      status | trace | explain
test       run | list
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from ..core.storage import CalendarState, StorageError

V2_COMMANDS = {
    "data",
    "activity",
    "rule",
    "constraint",
    "exception",
    "schedule",
    "analyze",
    "time",
    "task",
    "project",
    "assistant",
    "automation",
    "debug",
    "test",
    # Future: "activity" subcommands move/copy/split/merge/cancel/history (see command.txt)
}
V2_GLOBAL_OPTIONS = {"--load", "--save", "--reference-date", "--automations"}

# (command, subcommand) pairs that mutate persisted state.
MUTATION_SUBCOMMANDS = {
    ("activity", "add"),
    ("activity", "edit"),
    ("activity", "remove"),
    ("activity", "complete"),
    #NOTE Future: ("activity", "move"), ("activity", "copy"), ("activity", "split"),
    #         ("activity", "merge"), ("activity", "cancel"), ("activity", "history")
    ("exception", "add"),
    ("exception", "remove"),
    ("data", "backup"),
    ("data", "restore"),
    ("data", "migrate"),
    ("automation", "add"),
    ("automation", "enable"),
    ("automation", "disable"),
    ("automation", "remove"),
}


def _date_argument(parser: argparse.ArgumentParser, required: bool = False) -> None:
    parser.add_argument(
        "--start",
        required=required,
        help="Start date (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--end",
        required=required,
        help="End date (YYYY-MM-DD).",
    )


def _json_argument(parser: argparse.ArgumentParser, required: bool = True) -> None:
    parser.add_argument(
        "--json",
        required=required,
        help="JSON document.",
    )


def _id_argument(parser: argparse.ArgumentParser, required: bool = True) -> None:
    parser.add_argument(
        "--id",
        required=required,
        help="Entity ID.",
    )


def _v2_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python main.py")
    parser.add_argument("--load", default="data/calendar.json", help="Calendar JSON to load (default: data/calendar.json).")
    parser.add_argument("--save", default="data/calendar.json", help="Destination JSON path (default: data/calendar.json).")
    parser.add_argument(
        "--automations",
        default="data/automations.json",
        help="Automation state JSON path (default: data/automations.json).",
    )
    parser.add_argument(
        "--reference-date",
        default=date.today().isoformat(),
        help="Anchor date (YYYY-MM-DD) for the schedule window.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    # ------------------------------------------------------------------ data
    data = commands.add_parser("data")
    data_commands = data.add_subparsers(dest="data_command", required=True)
    data_commands.add_parser("validate")
    data_commands.add_parser("inspect")
    data_commands.add_parser("export")
    data_import = data_commands.add_parser("import")
    data_backup = data_commands.add_parser("backup")
    data_restore = data_commands.add_parser("restore")
    data_migrate = data_commands.add_parser("migrate")

    # ---------------------------------------------------------------- activity
    activity = commands.add_parser("activity")
    activity_commands = activity.add_subparsers(dest="activity_command", required=True)
    activity_commands.add_parser("list")
    activity_get = activity_commands.add_parser("get")
    _id_argument(activity_get)
    activity_add = activity_commands.add_parser("add")
    _json_argument(activity_add)
    activity_edit = activity_commands.add_parser("edit")
    activity_edit.add_argument("--id", help="Existing activity ID")
    _json_argument(activity_edit)
    activity_remove = activity_commands.add_parser("remove")
    _id_argument(activity_remove)
    activity_complete = activity_commands.add_parser("complete")
    _id_argument(activity_complete)
    #NOTE Future: add activity move/copy/split/merge/cancel/history subparsers here (see command.txt)

    # ------------------------------------------------------------------- rule
    rule = commands.add_parser("rule")
    rule_commands = rule.add_subparsers(dest="rule_command", required=True)
    rule_commands.add_parser("list")
    rule_commands.add_parser("check")
    rule_explain = rule_commands.add_parser("explain")
    _id_argument(rule_explain)

    # ---------------------------------------------------------------- exception
    exception = commands.add_parser("exception")
    exception_commands = exception.add_subparsers(dest="exception_command", required=True)
    exception_commands.add_parser("list")
    exception_get = exception_commands.add_parser("get")
    _id_argument(exception_get)
    exception_add = exception_commands.add_parser("add")
    _json_argument(exception_add)
    exception_remove = exception_commands.add_parser("remove")
    _id_argument(exception_remove)

    # ------------------------------------------------------------------ schedule
    schedule = commands.add_parser("schedule")
    schedule_commands = schedule.add_subparsers(dest="schedule_command", required=True)
    schedule_show = schedule_commands.add_parser("show")
    _date_argument(schedule_show, required=True)
    schedule_generate = schedule_commands.add_parser("generate")
    _date_argument(schedule_generate)
    schedule_preview = schedule_commands.add_parser("preview")
    _date_argument(schedule_preview)
    schedule_apply = schedule_commands.add_parser("apply")
    _date_argument(schedule_apply)
    _json_argument(schedule_apply)
    schedule_optimize = schedule_commands.add_parser("optimize")
    _date_argument(schedule_optimize)
    schedule_reschedule = schedule_commands.add_parser("reschedule")
    _date_argument(schedule_reschedule)
    schedule_compare = schedule_commands.add_parser("compare")
    _date_argument(schedule_compare)
    schedule_compare.add_argument("--compare-start", help="Start date (YYYY-MM-DD).")
    schedule_compare.add_argument("--compare-end", help="End date (YYYY-MM-DD).")
    #NOTE Future schedule subcommands (see command.txt):
    #   explain — why placed / not placed / prioritized / which constraints prevented
    #   validate — validate a proposed schedule
    #   history — schedule change history
    #   undo — undo a schedule change
    schedule_explain = schedule_commands.add_parser("explain")
    _id_argument(schedule_explain)
    schedule_validate = schedule_commands.add_parser("validate")
    _date_argument(schedule_validate, required=True)
    schedule_history = schedule_commands.add_parser("history")
    schedule_undo = schedule_commands.add_parser("undo")
    _id_argument(schedule_undo)

    # ------------------------------------------------------------------ analyze
    analyze = commands.add_parser("analyze")
    analyze_commands = analyze.add_subparsers(dest="analyze_command", required=True)
    for name in (
        "conflicts",
        "feasibility",
        "quota",
        "workload",
        "availability",
        "balance",
        "deadlines",
        "violations",
        "trends",
        "report",
    ):
        sub = analyze_commands.add_parser(name)
        _date_argument(sub)

    # ------------------------------------------------------------------- time
    time = commands.add_parser("time")
    time_commands = time.add_subparsers(dest="time_command", required=True)
    for name in (
        "available",
        "occupied",
        "remaining",
        "aggregate",
        "estimate",
        "distribute",
        "overlap",
        "difference",
    ):
        sub = time_commands.add_parser(name)
        _date_argument(sub)

    # ------------------------------------------------------------- constraint
    constraint = commands.add_parser("constraint")
    constraint_commands = constraint.add_subparsers(dest="constraint_command", required=True)
    constraint_commands.add_parser("list")
    constraint_check = constraint_commands.add_parser("check")
    _date_argument(constraint_check)
    constraint_explain = constraint_commands.add_parser("explain")
    _id_argument(constraint_explain)
    #NOTE Future: constraint list/check/explain — conditions scheduling must respect (see command.txt)

    # ------------------------------------------------------------- assistant
    assistant = commands.add_parser("assistant")
    assistant_commands = assistant.add_subparsers(dest="assistant_command", required=True)
    assistant_ask = assistant_commands.add_parser("ask")
    assistant_ask.add_argument("--question", required=True, help="Question text.")
    assistant_commands.add_parser("plan")
    assistant_commands.add_parser("review")
    assistant_explain = assistant_commands.add_parser("explain")
    _id_argument(assistant_explain)
    assistant_commands.add_parser("suggest")
    assistant_commands.add_parser("propose")
    assistant_task = assistant_commands.add_parser("task")
    #NOTE Future: assistant task — natural-language task intake (see command.txt)

    # ------------------------------------------------------------ automation
    automation = commands.add_parser("automation")
    automation_commands = automation.add_subparsers(
        dest="automation_command", required=True
    )
    automation_add = automation_commands.add_parser("add")
    _json_argument(automation_add)
    automation_add.add_argument(
        "--automations", default="automations.json", help="Automation state JSON path."
    )
    automation_commands.add_parser("list")
    automation_enable = automation_commands.add_parser("enable")
    _id_argument(automation_enable)
    automation_enable.add_argument(
        "--automations", default="automations.json", help="Automation state JSON path."
    )
    automation_disable = automation_commands.add_parser("disable")
    _id_argument(automation_disable)
    automation_disable.add_argument(
        "--automations", default="automations.json", help="Automation state JSON path."
    )
    automation_run = automation_commands.add_parser("run")
    _id_argument(automation_run)
    automation_run.add_argument(
        "--automations", default="automations.json", help="Automation state JSON path."
    )
    automation_remove = automation_commands.add_parser("remove")
    _id_argument(automation_remove)
    automation_remove.add_argument(
        "--automations", default="automations.json", help="Automation state JSON path."
    )

    # -------------------------------------------------------------- debug
    debug = commands.add_parser("debug")
    debug_commands = debug.add_subparsers(dest="debug_command", required=True)
    debug_status = debug_commands.add_parser("status")
    debug_trace = debug_commands.add_parser("trace")
    debug_trace.add_argument(
        "--target-command", required=True, help="Command to trace."
    )
    debug_explain = debug_commands.add_parser("explain")
    debug_explain.add_argument(
        "--target-command", required=True, help="Command to explain."
    )
    debug_simulate = debug_commands.add_parser("simulate")
    debug_simulate.add_argument(
        "--target-command", required=True, help="Command to simulate."
    )
    #NOTE Future: debug simulate — simulate a command without applying (see command.txt)

    # ------------------------------------------------------------- task
    task = commands.add_parser("task")
    task_commands = task.add_subparsers(dest="task_command", required=True)
    task_add = task_commands.add_parser("add")
    _json_argument(task_add)
    task_edit = task_commands.add_parser("edit")
    _id_argument(task_edit)
    _json_argument(task_edit)
    task_commands.add_parser("list")
    task_complete = task_commands.add_parser("complete")
    _id_argument(task_complete)
    task_defer = task_commands.add_parser("defer")
    _id_argument(task_defer)
    task_split = task_commands.add_parser("split")
    _id_argument(task_split)
    task_progress = task_commands.add_parser("progress")
    _id_argument(task_progress)
    # Future: task add/edit/list/complete/defer/split/progress (see command.txt)

    # ------------------------------------------------------------ project
    project = commands.add_parser("project")
    project_commands = project.add_subparsers(dest="project_command", required=True)
    project_add = project_commands.add_parser("add")
    _json_argument(project_add)
    project_commands.add_parser("list")
    project_status = project_commands.add_parser("status")
    _id_argument(project_status)
    project_progress = project_commands.add_parser("progress")
    _id_argument(project_progress)
    #NOTE Future: project add/list/status/progress (see command.txt)

    # -------------------------------------------------------------------- test
    test = commands.add_parser("test")
    test_commands = test.add_subparsers(dest="test_command", required=True)
    test_commands.add_parser("run")
    test_commands.add_parser("list")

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
    if args.load and Path(args.load).exists():
        return CalendarState.load(args.load)
    return CalendarState()


def _v2_save(state: CalendarState, args: argparse.Namespace) -> None:
    if args.save:
        state.save(args.save)


def _v2_parse_json(value: str) -> dict:
    try:
        return json.loads(value)
    except json.JSONDecodeError as error:
        raise StorageError(f"Invalid JSON: {error}") from None


def _v2_parse_date(value: str) -> date:
    return date.fromisoformat(value)


# ── Legacy command-parser compatibility shims for the desktop GUI ──
# The GUI's command bar (cal_engine/ui/commands.py) imports these from
# the old CLI arguments module. They wrap the core parser so the GUI
# keeps working unchanged alongside the v2 CLI.

from .parser import parse_command as _core_parse_command, parse_day_date as _core_parse_day_date
from ..core.domain import ActivityException


def _activity_from_tokens(tokens: list[str], reference: date) -> tuple:
    """Parse activity-definition tokens into a canonical activity."""
    text = "cal " + " ".join(tokens)
    result = _core_parse_command(text)
    if isinstance(result, ActivityException):
        raise ValueError("Expected an activity definition, got an exception.")
    if not isinstance(result, ActivityException):
        return result, reference
    raise ValueError(f"Expected an activity definition, got {type(result).__name__}")


def _parse_cli_date(value: str, reference: date) -> date:
    """Parse a CLI date string against a reference date."""
    return _core_parse_day_date(value, reference)


def _source_date(state, args, reference: date) -> date:
    """Resolve the source date for move/cancel/exception commands."""
    if getattr(args, "date", None):
        return _parse_cli_date(args.date, reference)
    return reference


def _direct_parser(action: str) -> argparse.ArgumentParser:
    """Argparse parser for direct mutation commands (--remove, --change, --move, --cancel, --exception)."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("name", help="Activity name or ID")
    parser.add_argument("--date", help="Date (D/M or ISO)")
    parser.add_argument("--time", help="Time range HH:MM-HH:MM")
    parser.add_argument("--to", help="Move to day")
    parser.add_argument("--cancel", action="store_true")
    parser.add_argument("--destination", help="Move destination day")
    parser.add_argument("--days", nargs="*")
    parser.add_argument("--daily", action="store_true")
    parser.add_argument("--priority", choices=["HIGH", "NORMAL", "LOW"])
    parser.add_argument("--changeable", action="store_true")
    parser.add_argument("--flexible", action="store_true")
    parser.add_argument("--move-to", dest="move_to")
    parser.add_argument("--except", nargs="*", dest="except_days")
    parser.add_argument("--until")
    parser.add_argument("--min")
    parser.add_argument("--max")
    parser.add_argument("--duration")
    parser.add_argument("--between")
    parser.add_argument("--due", nargs=2)
    return parser


def _query_parser(action: str) -> argparse.ArgumentParser:
    """Argparse parser for query commands (--schedule, --free, --conflicts, --check)."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--date")
    parser.add_argument("--from", dest="from_date")
    parser.add_argument("--to", dest="to_date")
    parser.add_argument("--time")
    return parser
