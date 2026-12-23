"""Calendar persistence."""
from __future__ import annotations

import json
import os
import tempfile
import copy
from dataclasses import dataclass
from pathlib import Path

from .domain import (
    Activity,
    ActivityException,
    CalendarDocument,
    DomainValidationError,
    Relationship,
    calendar_document_from_dict,
    validate_calendar_document,
)


class StorageError(ValueError):
    """A calendar document cannot be loaded, saved, or validated."""


@dataclass
class CalendarState:
    document: CalendarDocument

    def __init__(self, document: CalendarDocument | None = None):
        self.document = document or CalendarDocument()
        self.validate()

    @property
    def activities(self) -> list[Activity]:
        return self.document.activities

    @property
    def exceptions(self) -> list[ActivityException]:
        return self.document.exceptions

    @property
    def relationships(self) -> list[Relationship]:
        return self.document.relationships

    def validate(self) -> None:
        try:
            validate_calendar_document(self.document)
        except DomainValidationError as error:
            raise StorageError(str(error)) from None

    def copy(self) -> "CalendarState":
        return CalendarState(
            CalendarDocument(
                activities=copy.deepcopy(self.activities),
                exceptions=copy.deepcopy(self.exceptions),
                relationships=copy.deepcopy(self.relationships),
            )
        )

    def get_activity(self, activity_id: str) -> Activity | None:
        return next(
            (item for item in self.activities if item.id == activity_id),
            None,
        )

    def get_exception(self, exception_id: str) -> ActivityException | None:
        return next(
            (item for item in self.exceptions if item.id == exception_id),
            None,
        )

    def require_activity(self, activity_id: str) -> Activity:
        activity = self.get_activity(activity_id)
        if activity is None:
            raise StorageError(f"Unknown activity '{activity_id}'.")
        return activity

    def add_activity(self, activity: Activity) -> None:
        candidate = CalendarDocument(
            activities=[*self.activities, activity],
            exceptions=list(self.exceptions),
            relationships=list(self.relationships),
        )
        CalendarState(candidate)
        self.document = candidate

    def replace_activity(self, activity_id: str, activity: Activity) -> Activity:
        previous = self.require_activity(activity_id)
        if activity.id != activity_id:
            raise StorageError(
                f"Activity '{activity_id}' cannot be edited with a different ID."
            )
        candidate = CalendarDocument(
            activities=[
                activity if item.id == activity_id else item
                for item in self.activities
            ],
            exceptions=list(self.exceptions),
            relationships=list(self.relationships),
        )
        CalendarState(candidate)
        self.document = candidate
        return previous

    def remove_activity(self, activity_id: str) -> Activity:
        activity = self.require_activity(activity_id)
        candidate = CalendarDocument(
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
        CalendarState(candidate)
        self.document = candidate
        return activity

    #NOTE Future activity commands (see command.txt) — state methods to add:
    #   cancel_activity(activity_id) — preserve record, mark cancelled (distinct from remove/complete)
    #   complete_activity(activity_id) — record successful completion
    #   move_activity(activity_id, ...) — explicitly move an activity
    #   copy_activity(activity_id) — duplicate an activity
    #   split_activity(activity_id, ...) — divide an activity into sessions
    #   merge_activity(activity_id, ...) — combine compatible activities
    #
    # Design consideration — remove / cancel / complete must differ:
    #   remove:   Delete an activity from the calendar.
    #   cancel:   Preserve the activity record but mark it cancelled.
    #   complete: Record successful completion.

    def add_exception(self, exception: ActivityException) -> None:
        candidate = CalendarDocument(
            activities=list(self.activities),
            exceptions=[*self.exceptions, exception],
            relationships=list(self.relationships),
        )
        CalendarState(candidate)
        self.document = candidate

    def remove_exception(self, exception_id: str) -> ActivityException:
        exception = self.get_exception(exception_id)
        if exception is None:
            raise StorageError(f"Unknown exception '{exception_id}'.")
        candidate = CalendarDocument(
            activities=list(self.activities),
            exceptions=[
                item for item in self.exceptions if item.id != exception_id
            ],
            relationships=list(self.relationships),
        )
        CalendarState(candidate)
        self.document = candidate
        return exception

    def add_relationship(self, relationship: Relationship) -> None:
        candidate = CalendarDocument(
            activities=list(self.activities),
            exceptions=list(self.exceptions),
            relationships=[*self.relationships, relationship],
        )
        CalendarState(candidate)
        self.document = candidate

    def to_dict(self) -> dict:
        return self.document.to_dict()

    @classmethod
    def from_dict(cls, data: dict) -> "CalendarState":
        try:
            if data.get("version") == 1:
                from .migration import migrate_legacy_document

                return cls(migrate_legacy_document(data))
            return cls(calendar_document_from_dict(data))
        except (KeyError, TypeError, ValueError) as error:
            raise StorageError(f"Invalid v2 calendar document: {error}") from None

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
