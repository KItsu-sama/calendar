import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(*args):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "main.py"), *map(str, args)],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def _add(path, name, *definition):
    load = ("--load", path) if path.exists() else ()
    result = _run(
        "--reference-date",
        "2026-09-21",
        *load,
        "--save",
        path,
        "--add",
        definition[0],
        name,
        *definition[1:],
    )
    assert result.returncode == 0, result.stderr


def test_legacy_definition_still_prints_structured_json():
    result = _run("--fixed", "school", "--daily", "--time", "07:00-11:30", "--except", "sunday")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["id"] == "school"


def test_master_parser_preserves_abbreviated_global_options():
    result = _run("--ref", "2026-09-21", "--schedule", "--date", "2026-09-21")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["start_date"] == "2026-09-21"


def test_debug_traces_steps_without_changing_command_output():
    args = ("--schedule", "--date", "2026-09-21")
    normal = _run(*args)
    debug_before = _run("--debug", *args)
    debug_after = _run(*args[:1], "--debug", *args[1:])

    assert normal.returncode == debug_before.returncode == debug_after.returncode == 0
    assert debug_before.stdout == normal.stdout
    assert debug_after.stdout == normal.stdout
    assert "TRACE start cli.main" in debug_before.stderr
    assert "TRACE start action.detect" in debug_before.stderr
    assert "DEBUG REPORT" in debug_before.stderr
    assert "TRACE" not in normal.stderr


def test_debug_reports_failure_context_and_preserves_cli_error(tmp_path):
    result = _run("--debug", "--load", tmp_path / "missing.json", "--schedule")

    assert result.returncode == 2
    assert "Error: Could not load calendar state" in result.stderr
    assert "TRACE failed state.load" in result.stderr
    assert '"stage": "state.load"' in result.stderr
    assert '"location":' in result.stderr


def test_debug_help_is_successful_and_lists_debug_option():
    result = _run("--debug", "--help")

    assert result.returncode == 0
    assert "--debug" in result.stdout
    assert '"failure": null' in result.stderr
    assert "TRACE failed" not in result.stderr


def test_help_lists_reset_and_wipe_options():
    result = _run("--help")

    assert result.returncode == 0
    assert "--reset" in result.stdout
    assert "--wipe" in result.stdout
    assert "Wipe all schedules" in result.stdout


def test_reset_and_wipe_clear_saved_calendar(tmp_path):
    path = tmp_path / "state.json"
    _add(path, "school", "--fixed", "--daily", "--time", "07:00-11:30")

    for option in ("--reset", "--wipe"):
        reset_path = tmp_path / f"{option[2:]}.json"
        _add(reset_path, "lunch", "--fixed", "--daily", "--time", "13:00-14:00")

        result = _run("--load", reset_path, "--save", reset_path, option)

        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert output["status"] == "RESET"
        assert output["count"] == 1
        assert json.loads(reset_path.read_text(encoding="utf-8"))["rules"] == []


def test_debug_mutation_does_not_change_audit_history(tmp_path):
    definition = (
        "--reference-date", "2026-09-21", "--save",
        "--add", "--fixed", "lunch", "--daily", "--time", "13:00-14:00",
    )
    normal_path = tmp_path / "normal" / "state.json"
    debug_path = tmp_path / "debug" / "state.json"
    audit = Path("data/cal_changes.jsonl")

    before = audit.read_text(encoding="utf-8").splitlines() if audit.is_file() else []

    normal = _run(*definition[:3], normal_path, *definition[3:])
    debug = _run("--debug", *definition[:3], debug_path, *definition[3:])

    assert normal.returncode == debug.returncode == 0
    assert normal.stdout == debug.stdout

    after = audit.read_text(encoding="utf-8").splitlines()
    new_events = [json.loads(line) for line in after[len(before):]]
    for event in new_events:
        event.pop("timestamp")

    assert len(new_events) == 2
    assert new_events == [
        {"action": "ADD", "activities": ["lunch"], "details": "status=DIRECT_ADD"},
        {"action": "ADD", "activities": ["lunch"], "details": "status=DIRECT_ADD"},
    ]
    combined = "\n".join(after)
    assert "TRACE" not in combined
    assert "DEBUG REPORT" not in combined


def test_move_change_schedule_and_free_recalculate(tmp_path):
    path = tmp_path / "state.json"
    _add(path, "school", "--fixed", "--daily", "--time", "07:00-11:30", "--except", "sunday")
    _add(path, "lunch", "--fixed", "--daily", "--time", "13:00-14:00")
    _add(path, "math", "--fixed", "--wed", "--time", "15:00-16:00", "--changeable", "--move-to", "sat")

    moved = _run(
        "--reference-date", "2026-09-21", "--load", path, "--save", path,
        "--move", "math", "--to", "sat", "--date", "2026-09-23",
    )
    assert moved.returncode == 0, moved.stderr
    assert json.loads(moved.stdout)["status"] == "DIRECT_ADD"

    changed = _run(
        "--reference-date", "2026-09-21", "--load", path, "--save", path,
        "--change", "school", "--time", "07:30-12:00",
    )
    assert changed.returncode == 0, changed.stderr

    free = _run("--reference-date", "2026-09-21", "--load", path, "--free", "--date", "2026-09-21")
    intervals = json.loads(free.stdout)["free_time"]
    assert [(item["start"][11:16], item["end"][11:16]) for item in intervals] == [
        ("00:00", "07:30"),
        ("12:00", "13:00"),
        ("14:00", "00:00"),
    ]

    schedule = _run(
        "--reference-date", "2026-09-21", "--load", path,
        "--schedule", "--from", "2026-09-23", "--to", "2026-09-26",
    )
    assert schedule.returncode == 0, schedule.stderr
    items = json.loads(schedule.stdout)["schedule"]
    assert not any(item["start"].startswith("2026-09-23T15:") for item in items)
    assert any(item["activity_id"] == "math" and item["start"].startswith("2026-09-26T15:") for item in items)


def test_add_cancel_exception_and_remove_actions(tmp_path):
    path = tmp_path / "state.json"
    _add(path, "school", "--fixed", "--daily", "--time", "07:00-11:30", "--except", "sunday")
    _add(path, "lunch", "--fixed", "--daily", "--time", "13:00-14:00")
    _add(path, "math", "--fixed", "--wed", "--time", "15:00-16:00", "--changeable", "--move-to", "sat")

    modified = _run(
        "--reference-date", "2026-09-21", "--load", path, "--save", path,
        "--exception", "school", "--date", "2026-09-21", "--time", "07:30-08:00",
    )
    assert modified.returncode == 0, modified.stderr
    assert json.loads(modified.stdout)["status"] == "DIRECT_ADD"

    cancelled = _run(
        "--reference-date", "2026-09-21", "--load", path, "--save", path,
        "--cancel", "lunch", "--date", "2026-09-21",
    )
    assert cancelled.returncode == 0, cancelled.stderr
    assert json.loads(cancelled.stdout)["status"] == "CANCELLED"

    exception = _run(
        "--reference-date", "2026-09-21", "--load", path, "--save", path,
        "--exception", "math", "--date", "2026-09-23", "--move", "sat",
    )
    assert exception.returncode == 0, exception.stderr
    assert json.loads(exception.stdout)["status"] == "DIRECT_ADD"

    removed = _run(
        "--reference-date", "2026-09-21", "--load", path, "--save", path,
        "--remove", "school",
    )
    assert removed.returncode == 0, removed.stderr
    state = json.loads(path.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["lunch", "math"]


def _run_in(cwd, *args):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "main.py"), *map(str, args)],
        cwd=cwd,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def test_add_uses_default_calendar_without_load_save(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )

    result = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--add", "--fixed", "proj_cal", "--daily", "--time", "18:00-19:00",
    )

    assert result.returncode == 0, result.stderr
    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["proj_cal"]


def test_mutations_persist_to_default_calendar(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )

    added = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--add", "--fixed", "proj_cal", "--daily", "--time", "18:00-19:00",
    )
    assert added.returncode == 0, added.stderr

    changed = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--change", "proj_cal", "--time", "17:00-18:00",
    )
    assert changed.returncode == 0, changed.stderr

    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["proj_cal"]
    assert state["rules"][0]["time_constraints"]["fixed_interval"] == {
        "start_time": "17:00",
        "end_time": "18:00",
    }


def test_save_only_loads_existing_calendar(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )

    seeded = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--load", calendar, "--save", calendar,
        "--add", "--fixed", "proj_cal", "--daily", "--time", "18:00-19:00",
    )
    assert seeded.returncode == 0, seeded.stderr

    added = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--save", calendar,
        "--add", "--fixed", "proj_web", "--daily", "--time", "19:00-20:00",
    )
    assert added.returncode == 0, added.stderr

    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["proj_cal", "proj_web"]


def test_save_only_creates_missing_calendar(tmp_path):
    calendar = tmp_path / "new.json"

    result = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--save", calendar,
        "--add", "--fixed", "proj_cal", "--daily", "--time", "18:00-19:00",
    )

    assert result.returncode == 0, result.stderr
    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["proj_cal"]


def test_load_only_saves_back(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )

    seeded = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--load", calendar, "--save", calendar,
        "--add", "--fixed", "proj_cal", "--daily", "--time", "18:00-19:00",
    )
    assert seeded.returncode == 0, seeded.stderr

    changed = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--load", calendar,
        "--change", "proj_cal", "--time", "17:00-18:00",
    )
    assert changed.returncode == 0, changed.stderr

    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert state["rules"][0]["time_constraints"]["fixed_interval"] == {
        "start_time": "17:00",
        "end_time": "18:00",
    }


def test_batch_adds_multiple_activities_to_default_calendar(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )
    batch = tmp_path / "projects.txt"
    batch.write_text(
        'event "proj_cal"\n  daily 18:00-19:00\n'
        '\n'
        'event "proj_web"\n  daily 19:00-20:00\n',
        encoding="utf-8",
    )

    result = _run_in(tmp_path, "--batch", batch)

    assert result.returncode == 0, result.stderr
    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["proj_cal", "proj_web"]


def test_add_multiple_activities_with_shared_options(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )

    result = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--load", calendar, "--save", calendar,
        "--add", "--todo", "proj_cal", "proj_web", "proj_grid",
        "--daily", "--min", "30m", "--max", "1h", "--time", "18:00-20:00",
    )

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["status"] == "ADDED"
    assert output["activity_ids"] == ["proj_cal", "proj_web", "proj_grid"]

    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["proj_cal", "proj_web", "proj_grid"]
    for rule in state["rules"]:
        assert rule["time_constraints"]["min_duration_minutes"] == 30
        assert rule["time_constraints"]["max_duration_minutes"] == 60


def test_add_multiple_activities_to_group_creates_group(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )

    result = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--load", calendar, "--save", calendar,
        "--add", "--todo", "proj_cal", "proj_web", "proj_grid",
        "--daily", "--min", "30m", "--max", "1h", "--time", "18:00-20:00",
        "--group", "code_proj",
    )

    assert result.returncode == 0, result.stderr
    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert [rule["id"] for rule in state["rules"]] == ["proj_cal", "proj_web", "proj_grid"]
    assert all(rule["group_ids"] == ["code_proj"] for rule in state["rules"])

    config = json.loads((tmp_path / "data/groups_schedules.json").read_text(encoding="utf-8"))
    assert any(group["id"] == "code_proj" for group in config["groups"])


def test_add_single_activity_to_group_creates_group(tmp_path):
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps({"version": 1, "rules": [], "exceptions": []}),
        encoding="utf-8",
    )

    result = _run_in(
        tmp_path,
        "--reference-date", "2026-09-21",
        "--load", calendar, "--save", calendar,
        "--add", "--todo", "proj_cal",
        "--daily", "--min", "30m", "--max", "1h", "--time", "18:00-19:00",
        "--group", "code_proj",
    )

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["activity_id"] == "proj_cal"

    state = json.loads(calendar.read_text(encoding="utf-8"))
    assert state["rules"][0]["group_ids"] == ["code_proj"]

    config = json.loads((tmp_path / "data/groups_schedules.json").read_text(encoding="utf-8"))
    assert [group["id"] for group in config["groups"]] == ["code_proj"]


def test_preview_conflicts_and_generate_prompt(tmp_path):
    path = tmp_path / "state.json"
    _add(path, "school", "--fixed", "--daily", "--time", "07:00-11:30", "--except", "sunday")
    _add(path, "math", "--fixed", "--wed", "--time", "15:00-16:00", "--changeable", "--move-to", "sat")
    _add(path, "gaming", "--optional", "--wed", "--time", "16:00-17:00")
    _add(path, "homework", "--todo", "--min", "30m", "--max", "90m", "--due", "fri", "21:00")
    args = ("--reference-date", "2026-09-21", "--load", path)

    preview = _run(*args, "--preview", "--fixed", "exam-review", "--wed", "--time", "15:00-18:00")
    assert preview.returncode == 0, preview.stderr
    assert json.loads(preview.stdout)["status"] == "REQUIRES_AI"

    conflicts = _run(*args, "--conflicts", "--fixed", "exam-review", "--wed", "--time", "15:00-18:00")
    assert conflicts.returncode == 0, conflicts.stderr
    assert len(json.loads(conflicts.stdout)["conflicts"]) == 2

    prompt = _run(*args, "--generate-prompt", "--fixed", "exam-review", "--wed", "--time", "15:00-18:00")
    assert prompt.returncode == 0, prompt.stderr
    assert "[CURRENT SCHEDULE MATRIX - TARGET WINDOW]" in prompt.stdout
    assert "homework" in prompt.stdout
    assert "[REQUIRED OUTPUT FORMAT]" in prompt.stdout
