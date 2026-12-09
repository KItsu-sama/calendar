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
        if not isinstance(data, dict) or data.get("version") != 1:
            raise StorageError("Calendar state must be an object with version 1.")
        if not isinstance(data.get("rules"), list) or not isinstance(data.get("exceptions"), list):
            raise StorageError("Calendar state must contain 'rules' and 'exceptions' arrays.")
        try:
            return cls(
                rules=[activity_rule_from_dict(item) for item in data["rules"]],
                exceptions=[calendar_exception_from_dict(item) for item in data["exceptions"]],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise StorageError(f"Invalid calendar state: {error}") from None

    @classmethod
    def load(cls, path: str | Path) -> "CalendarState":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise StorageError(f"Could not load calendar state '{path}': {error}") from None
        return cls.from_dict(data)

    def save(self, path: str | Path) -> None:
        """Save calendar state to JSON atomically using a unique temporary file.

        The save is atomic: the destination file is either fully updated or left
        unchanged if an error occurs during the write.

        Uses tempfile.mkstemp() with a unique prefix in the same directory
        to avoid conflicts with concurrent saves or leftover .tmp files,
        then os.replace() for atomic rename.
        """
        destination = Path(path)
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Create a unique temporary file in the same directory to avoid
            # conflicts with concurrent saves or leftover .tmp files.
            fd, temporary_path = tempfile.mkstemp(
                suffix=".tmp",
                dir=str(destination.parent),
                prefix="cal_state_",
            )
            os.close(fd)
            try:
                with open(temporary_path, "w", encoding="utf-8") as f:
                    f.write(
                        json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n"
                    )
                # Atomically replace the destination with the temporary file.
                os.replace(temporary_path, str(destination))
            except BaseException:
                # Clean up the temporary file on any failure.
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
                raise
        except OSError as error:
            raise StorageError(f"Could not save calendar state '{path}': {error}") from None
