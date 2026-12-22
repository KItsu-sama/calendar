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
from .v2_resolver import ScheduleResolver


class StorageError(ValueError):
    """The calendar state cannot be loaded, saved, or validated."""


@dataclass
class CalendarState:
    """In-memory calendar database with explicit JSON persistence.

    Supports activity-based calendar state (v2) with full CRUD operations.
    This replaces the legacy rule-based CalendarState.
    """

    activities: list = field(default_factory=list)
    exceptions: list = field(default_factory=list)
    relationships: list = field(default_factory=list)

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Validate calendar state integrity."""

        # Validate each activity against the schema
        for activity in self.activities:
            try:
                validate_activity_rule(activity)
            except Exception as error:
                raise StorageError(
                    f"Invalid activity '{activity.id}': {error}"
                ) from None

        # Validate each exception against the schema
        rule_ids: set[str] = {a.id for a in self.activities}
        exception_ids: set[str] = set()
        for exception in self.exceptions:
            try:
                validate_calendar_exception(exception)
            except Exception as error:
                raise StorageError(
                    f"Invalid exception '{exception.id}': {error}"
                ) from None
            if exception.rule_id not in rule_ids:
                raise StorageError(
                    f"Exception '{exception.id}' refers to unknown activity "
                    f"'{exception.rule_id}'."
                )
            exception_ids.add(exception.id)

        # Check exception ID uniqueness
        if len(exception_ids) != len(self.exceptions):
            raise StorageError("Exception IDs must be unique.")

    @property
    def rules(self) -> list:
        """Alias for activities (legacy rule-based access)."""
        return self.activities

    def get_rule(self, rule_id: str):
        """Get an activity/rule by id (legacy alias for get_activity)."""
        return self.get_activity(rule_id)

    def require_rule(self, rule_id: str):
        """Get an activity/rule by id or raise (legacy alias for require_activity)."""
        return self.require_activity(rule_id)

    def _validate(self) -> None:
        """Legacy alias for validate()."""
        self.validate()

    def copy(self) -> "CalendarState":
        return CalendarState(
            activities=copy.deepcopy(self.activities),
            exceptions=copy.deepcopy(self.exceptions),
            relationships=copy.deepcopy(self.relationships),
        )

    def resolver(self) -> ScheduleResolver:
        from .domain import CalendarDocument

        document = CalendarDocument(
            activities=self.activities,
            exceptions=self.exceptions,
            relationships=self.relationships,
        )
        return ScheduleResolver(document)

    def get_activity(self, activity_id: str) -> object | None:
        return next(
            (item for item in self.activities if item.id == activity_id),
            None,
        )

    def get_exception(self, exception_id: str) -> object | None:
        return next(
            (item for item in self.exceptions if item.id == exception_id),
            None,
        )

    def require_activity(self, activity_id: str) -> object:
        activity = self.get_activity(activity_id)
        if activity is None:
            raise StorageError(f"Unknown activity '{activity_id}'.")
        return activity

    def add_activity(self, activity: object) -> None:
        """Add an activity transactionally.

        The operation is atomic: if validation fails, the state is unchanged.
        Uses a copy-and-validate pattern to ensure atomicity.
        """
        candidate = type(self)(
            activities=[*self.activities, activity],
            exceptions=list(self.exceptions),
            relationships=list(self.relationships),
        )
        CalendarState.validate(candidate)
        self.activities = candidate.activities
        self.exceptions = candidate.exceptions
        self.relationships = candidate.relationships

    def replace_activity(self, activity_id: str, activity: object) -> object:
        previous = self.require_activity(activity_id)
        if activity.id != activity_id:
            raise StorageError(
                f"Activity '{activity_id}' cannot be edited with a different ID."
            )
        candidate = type(self)(
            activities=[
                activity if item.id == activity_id else item
                for item in self.activities
            ],
            exceptions=list(self.exceptions),
            relationships=list(self.relationships),
        )
        CalendarState.validate(candidate)
        self.activities = candidate.activities
        self.exceptions = candidate.exceptions
        self.relationships = candidate.relationships
        return previous

    def remove_activity(self, activity_id: str) -> object:
        activity = self.require_activity(activity_id)
        candidate = type(self)(
            activities=[item for item in self.activities if item.id != activity_id],
            exceptions=[
                item
                for item in self.exceptions
                if item.target_activity_id != activity_id
            ],
            relationships=[
                item
                for item in self.relationships
                if item.parent_id != activity_id and item.child_id != activity_id
            ],
        )
        CalendarState.validate(candidate)
        self.activities = candidate.activities
        self.exceptions = candidate.exceptions
        self.relationships = candidate.relationships
        return activity

    def add_exception(self, exception: object) -> None:
        candidate = type(self)(
            activities=list(self.activities),
            exceptions=[*self.exceptions, exception],
            relationships=list(self.relationships),
        )
        CalendarState.validate(candidate)
        self.activities = candidate.activities
        self.exceptions = candidate.exceptions
        self.relationships = candidate.relationships

    def remove_exception(self, exception_id: str) -> object:
        exception = self.get_exception(exception_id)
        if exception is None:
            raise StorageError(f"Unknown exception '{exception_id}'.")
        candidate = type(self)(
            activities=list(self.activities),
            exceptions=[
                item for item in self.exceptions if item.id != exception_id
            ],
            relationships=list(self.relationships),
        )
        CalendarState.validate(candidate)
        self.activities = candidate.activities
        self.exceptions = candidate.exceptions
        self.relationships = candidate.relationships
        return exception

    def add_relationship(self, relationship: object) -> None:
        candidate = type(self)(
            activities=list(self.activities),
            exceptions=list(self.exceptions),
            relationships=[*self.relationships, relationship],
        )
        CalendarState.validate(candidate)
        self.activities = candidate.activities
        self.exceptions = candidate.exceptions
        self.relationships = candidate.relationships

    def to_dict(self) -> dict:
        return {
            "activities": [
                activity.to_dict() if hasattr(activity, "to_dict") else vars(activity)
                for activity in self.activities
            ],
            "exceptions": [
                exc.to_dict() if hasattr(exc, "to_dict") else vars(exc) for exc in self.exceptions
            ],
            "relationships": [
                rel.to_dict() if hasattr(rel, "to_dict") else vars(rel) for rel in self.relationships
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CalendarState":
        try:
            from .models import Activity, ActivityException

            activities = data.get("activities", [])
            exceptions = data.get("exceptions", [])
            relationships = data.get("relationships", [])

            act_objs = []
            for a in activities:
                if isinstance(a, dict):
                    act_objs.append(
                        Activity.from_dict(a) if hasattr(Activity, "from_dict") else Activity(**a)
                    )
                else:
                    act_objs.append(a)

            exc_objs = []
            for e in exceptions:
                if isinstance(e, dict):
                    exc_objs.append(
                        ActivityException.from_dict(e) if hasattr(ActivityException, "from_dict") else ActivityException(**e)
                    )
                else:
                    exc_objs.append(e)

            rel_objs = []
            for r in relationships:
                if isinstance(r, dict):
                    rel_objs.append(Relationship(**r) if hasattr(Relationship, "__init__") else r)
                else:
                    rel_objs.append(r)

            return cls(
                activities=act_objs,
                exceptions=exc_objs,
                relationships=rel_objs,
            )
        except Exception as error:
            raise StorageError(f"Invalid calendar document: {error}") from None

    @classmethod
    def load(cls, path: str | Path) -> "CalendarState":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise StorageError(f"Could not load calendar '{path}': {error}") from None
        return cls.from_dict(data)

    def save(self, path: str | Path) -> None:
        destination = Path(path)
        temporary_path: str | None = None
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary_path = tempfile.mkstemp(
                suffix=".tmp",
                dir=str(destination.parent),
                prefix="calendar_",
            )
            os.close(fd)
            with open(temporary_path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n")
            os.replace(temporary_path, destination)
        except OSError as error:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
            raise StorageError(f"Could not save calendar '{destination}': {error}") from None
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
