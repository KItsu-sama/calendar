"""Calendar-state persistence for direct-manipulation commands.

The CLI is stateless by default. Callers explicitly load/save this JSON document;
within an invocation all calculations use the same immutable-by-convention state.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from jsonschema.exceptions import ValidationError

from .models import (
    ActivityRule,
    CalendarException,
    activity_rule_from_dict,
    calendar_exception_from_dict,
    validate_activity_rule,
    validate_calendar_exception,
)
from .resolver import ScheduleResolver


class StorageError(ValueError):
    """The calendar state cannot be loaded, saved, or validated."""


@dataclass
class CalendarState:
    """In-memory calendar database with explicit JSON persistence."""

    rules: list[ActivityRule] = field(default_factory=list)
    exceptions: list[CalendarException] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Validate calendar state integrity. O(R + E)."""

        # Validate each rule against the JSON schema before inserting IDs.
        for rule in self.rules:
            try:
                validate_activity_rule(rule)
            except ValidationError as error:
                raise StorageError(
                    f"Invalid activity rule '{rule.id}': {error.message}"
                ) from None

        # Check rule ID uniqueness using a set for O(1) lookups.
        rule_ids: set[str] = {rule.id for rule in self.rules}
        if len(rule_ids) != len(self.rules):
            raise StorageError("Activity rule IDs must be unique.")

        # Validate each exception against the JSON schema before inserting IDs,
        # then check that its referenced rule exists (O(1) via rule_ids set).
        exception_ids: set[str] = set()
        for exception in self.exceptions:
            try:
                validate_calendar_exception(exception)
            except ValidationError as error:
                raise StorageError(
                    f"Invalid exception '{exception.id}': {error.message}"
                ) from None
            if exception.rule_id not in rule_ids:
                raise StorageError(
                    f"Exception '{exception.id}' refers to unknown rule '{exception.rule_id}'."
                )
            exception_ids.add(exception.id)

        # Check exception ID uniqueness using a set for O(1) lookups.
        if len(exception_ids) != len(self.exceptions):
            raise StorageError("Exception IDs must be unique.")

    def copy(self) -> "CalendarState":
        return CalendarState(
            rules=copy.deepcopy(self.rules),
            exceptions=copy.deepcopy(self.exceptions),
        )

    def resolver(self) -> ScheduleResolver:
        return ScheduleResolver(rules=self.rules, exceptions=self.exceptions)

    def get_rule(self, rule_id: str) -> ActivityRule | None:
        return next((rule for rule in self.rules if rule.id == rule_id), None)

    def require_rule(self, rule_id: str) -> ActivityRule:
        rule = self.get_rule(rule_id)
        if rule is None:
            raise StorageError(f"Unknown activity '{rule_id}'.")
        return rule

    def add_rule(self, rule: ActivityRule) -> None:
        """Add a rule transactionally.

        The operation is atomic: if validation fails, the state is unchanged.
        Uses a copy-and-validate pattern to ensure atomicity.
        """
        state = self.copy()
        if state.get_rule(rule.id) is not None:
            raise StorageError(f"Activity '{rule.id}' already exists.")
        state.rules.append(copy.deepcopy(rule))
        state._validate()
        # Commit the validated copy.
        self.rules = state.rules
        self.exceptions = state.exceptions

    def replace_rule(self, rule: ActivityRule) -> None:
        """Replace a rule transactionally.

        The operation is atomic: if validation fails, the state is unchanged.
        Uses a copy-and-validate pattern to ensure atomicity.
        """
        state = self.copy()
        index = next((i for i, item in enumerate(state.rules) if item.id == rule.id), None)
        if index is None:
            raise StorageError(f"Unknown activity '{rule.id}'.")
        state.rules[index] = copy.deepcopy(rule)
        state._validate()
        # Commit the validated copy.
        self.rules = state.rules
        self.exceptions = state.exceptions

    def remove_rule(self, rule_id: str) -> None:
        """Remove a rule transactionally.

        The operation is atomic: if validation fails, the state is unchanged.
        Also removes any exceptions referencing the removed rule.
        Uses a copy-and-validate pattern to ensure atomicity.
        """
        state = self.copy()
        state.require_rule(rule_id)
        state.rules = [rule for rule in state.rules if rule.id != rule_id]
        state.exceptions = [item for item in state.exceptions if item.rule_id != rule_id]
        state._validate()
        # Commit the validated copy.
        self.rules = state.rules
        self.exceptions = state.exceptions

    def add_exception(self, exception: CalendarException) -> None:
        """Add an exception transactionally.

        The operation is atomic: if validation fails, the state is unchanged.
        Uses a copy-and-validate pattern to ensure atomicity.
        """
        state = self.copy()
        # Check for duplicate exception ID (handled by _validate too, but early
        # rejection keeps the error message consistent).
        if any(item.id == exception.id for item in state.exceptions):
            raise StorageError(f"Exception '{exception.id}' already exists.")
        state.exceptions.append(copy.deepcopy(exception))
        state._validate()
        # Commit the validated copy.
        self.rules = state.rules
        self.exceptions = state.exceptions

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "rules": [rule.to_dict() for rule in self.rules],
            "exceptions": [exception.to_dict() for exception in self.exceptions],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CalendarState":
        # Auto-migrate old calendar formats to the new layout (version 1 with rules/exceptions)
        if isinstance(data, list):
            # Old format: flat list of activity objects
            rules = [_activity_rule_from_old_format(item) for item in data]
            return cls(rules=rules, exceptions=[])
        if isinstance(data, dict):
            if "version" in data and data["version"] != 1:
                raise StorageError(
                    f"Unsupported calendar version: {data['version']!r}"
                )
            # Check if already in new format (version 1 with rules/exceptions)
            if data.get("version") == 1 and isinstance(data.get("rules"), list) and isinstance(data.get("exceptions"), list):
                # Already in new format, proceed with standard parsing
                try:
                    return cls(
                        rules=[activity_rule_from_dict(item) for item in data["rules"]],
                        exceptions=[calendar_exception_from_dict(item) for item in data["exceptions"]],
                    )
                except (KeyError, TypeError, ValueError) as error:
                    raise StorageError(f"Invalid calendar state: {error}") from None
            elif "id" in data and "name" in data:
                # Old dict format: single activity rule, wrap it
                try:
                    rule = _activity_rule_from_old_format(data)
                    return cls(rules=[rule], exceptions=[])
                except Exception:
                    raise StorageError(f"Invalid old format rule: {data}")
            else:
                # Unknown format, try standard parsing first, then migration
                rules = data.get("rules", [])
                exceptions = data.get("exceptions", [])
                try:
                    return cls(
                        rules=[activity_rule_from_dict(item) for item in rules],
                        exceptions=[calendar_exception_from_dict(item) for item in exceptions],
                    )
                except (KeyError, TypeError, ValueError):
                    pass
            # Fallback: try to migrate from any remaining old format
            try:
                return cls._migrate_from_old_format(data)
            except StorageError as e:
                raise StorageError(f"Could not load calendar state: invalid format. Original error: {e}") from None
        # Should not reach here, but fallback
        raise StorageError("Could not parse calendar state")

    @classmethod
    def _migrate_from_old_format(cls, data: dict) -> "CalendarState":
        """Migrate from old calendar formats to the new layout."""
        rules = []
        exceptions = []

        # Handle flat list of rules (most common old format)
        if isinstance(data.get("rules"), list):
            for item in data["rules"]:
                rule = _convert_old_rule_dict(item)
                if rule is not None:
                    rules.append(rule)

        # Handle exceptions if present
        if isinstance(data.get("exceptions"), list):
            for item in data["exceptions"]:
                exc = _convert_old_exception_dict(item)
                if exc is not None:
                    exceptions.append(exc)

        return cls(rules=rules, exceptions=exceptions)

    @classmethod
    def load(cls, path: str | Path) -> "CalendarState":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise StorageError(f"Could not load calendar state '{path}': {error}") from None
        return cls.from_dict(data)

    def save(self, path: str | Path) -> None:
        """Save calendar state to JSON atomically using a unique temporary file."""
        destination = Path(path)
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary_path = tempfile.mkstemp(
                suffix=".tmp",
                dir=str(destination.parent),
                prefix="cal_state_",
            )
            os.close(fd)
            try:
                with open(temporary_path, "w", encoding="utf-8") as file:
                    file.write(
                        json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n"
                    )
                os.replace(temporary_path, str(destination))
            except BaseException:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
                raise
        except OSError as error:
            raise StorageError(f"Could not save calendar state '{path}': {error}") from None


def _convert_old_rule_dict(data: dict) -> ActivityRule | None:
    """Convert an old-style rule dict to ActivityRule."""
    if not isinstance(data, dict):
        return None
    try:
        from .models import (
            Flexibility,
            Priority,
            RecurrenceType,
            TimeWindow,
            Recurrence,
            TimeConstraints,
        )

        # Extract recurrence
        recurrence_data = data.get("recurrence", {})
        rec_type = recurrence_data.get("type", "WEEKLY")
        days_of_week = recurrence_data.get("days_of_week", [])
        valid_from = recurrence_data.get("valid_from")

        recurrence = Recurrence(
            type=RecurrenceType(rec_type) if isinstance(rec_type, str) else RecurrenceType.WEEKLY,
            days_of_week=days_of_week or [],
            valid_from=valid_from,
        )

        # Extract time constraints
        tc_data = data.get("time_constraints", {})
        fixed_interval = tc_data.get("fixed_interval")
        if fixed_interval:
            tw = TimeWindow(start_time=fixed_interval.get("start_time", "07:00"), end_time=fixed_interval.get("end_time", "08:00"))
            time_constraints = TimeConstraints(fixed_interval=tw)
        else:
            time_constraints = TimeConstraints()

        return ActivityRule(
            id=data.get("id", ""),
            name=data.get("name", ""),
            flexibility=Flexibility(data.get("flexibility", "FIXED")),
            priority=Priority(data.get("priority", "NORMAL")),
            recurrence=recurrence,
            time_constraints=time_constraints,
            move_options=None,
        )
    except Exception:
        return None


def _activity_rule_from_old_format(data: dict) -> ActivityRule:
    """Parse an activity rule from an old/dict format object."""
    from .models import (
        Flexibility,
        Priority,
        RecurrenceType,
        TimeWindow,
        Recurrence,
        TimeConstraints,
    )

    # Extract recurrence
    recurrence_data = data.get("recurrence", {})
    rec_type = recurrence_data.get("type", "WEEKLY")
    days_of_week = recurrence_data.get("days_of_week", [])
    valid_from = recurrence_data.get("valid_from")

    recurrence = Recurrence(
        type=RecurrenceType(rec_type) if isinstance(rec_type, str) else RecurrenceType.WEEKLY,
        days_of_week=days_of_week or [],
        valid_from=valid_from,
    )

    # Extract time constraints
    tc_data = data.get("time_constraints", {})
    fixed_interval = tc_data.get("fixed_interval")
    if fixed_interval:
        tw = TimeWindow(start_time=fixed_interval.get("start_time", "07:00"), end_time=fixed_interval.get("end_time", "08:00"))
        time_constraints = TimeConstraints(fixed_interval=tw)
    else:
        time_constraints = TimeConstraints()

    return ActivityRule(
        id=data.get("id", ""),
        name=data.get("name", ""),
        flexibility=Flexibility(data.get("flexibility", "FIXED")),
        priority=Priority(data.get("priority", "NORMAL")),
        recurrence=recurrence,
        time_constraints=time_constraints,
        move_options=None,
    )
