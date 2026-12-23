"""Version 2 activity domain model.

This module is the canonical runtime model.  Version-1 ``ActivityRule`` and
``CalendarException`` objects are accepted only by the migration boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from jsonschema import validate as _jsonschema_validate
from jsonschema.exceptions import ValidationError


class ActivityType(str, Enum):
    FIXED = "fixed"
    FLEXIBLE = "flexible"
    EVENT = "event"
    EXCEPTION = "exception"


class ActivityStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class EventKind(str, Enum):
    DUE = "due"
    AT = "at"


class Importance(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class Priority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class SchedulingPolicy(str, Enum):
    FIXED = "fixed"
    CHANGEABLE = "changeable"
    FLEXIBLE = "flexible"
    OPTIONAL = "optional"


class RecurrenceType(str, Enum):
    ONCE = "once"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"
    NONE = "none"  # For fixed activities that do not recur


class OccurrenceAction(str, Enum):
    CANCEL = "cancel"
    MOVE = "move"
    CHANGE_TIME = "change_time"


class QuotaPeriod(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"
    CUSTOM = "custom"


class DomainValidationError(ValueError):
    """The v2 domain object cannot be represented safely."""


@dataclass
class TimeInterval:
    start_time: str
    end_time: str

    def to_dict(self) -> dict:
        return {"start_time": self.start_time, "end_time": self.end_time}


@dataclass
class RecurrenceRule:
    type: RecurrenceType
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    weekdays: list[str] = field(default_factory=list)
    month_dates: list[int] = field(default_factory=list)
    month: Optional[int] = None
    month_day: Optional[int] = None
    count: Optional[int] = None
    except_days: list[str] = field(default_factory=list)
    time_interval: Optional[TimeInterval] = None

    def to_dict(self) -> dict:
        data: dict[str, Any] = {"type": self.type.value}
        optional = {
            "start_date": self.start_date,
            "end_date": self.end_date,
            "month": self.month,
            "month_day": self.month_day,
            "count": self.count,
        }
        data.update({key: value for key, value in optional.items() if value is not None})
        if self.weekdays:
            data["weekdays"] = list(self.weekdays)
        if self.month_dates:
            data["month_dates"] = list(self.month_dates)
        if self.except_days:
            data["except_days"] = list(self.except_days)
        if self.time_interval:
            data["time_interval"] = self.time_interval.to_dict()
        return data


@dataclass
class Quota:
    min: int
    max: int
    period: QuotaPeriod
    start_date: Optional[str] = None
    end_date: Optional[str] = None

    def to_dict(self) -> dict:
        data = {"min": self.min, "max": self.max, "period": self.period.value}
        if self.start_date:
            data["start_date"] = self.start_date
        if self.end_date:
            data["end_date"] = self.end_date
        return data


@dataclass
class SessionConstraints:
    min: int
    max: int

    def to_dict(self) -> dict:
        return {"min": self.min, "max": self.max}


@dataclass
class Availability:
    allowed_days: list[str] = field(default_factory=list)
    allowed_windows: list[TimeInterval] = field(default_factory=list)
    start_date: Optional[str] = None
    end_date: Optional[str] = None

    def to_dict(self) -> dict:
        data: dict[str, Any] = {}
        if self.allowed_days:
            data["allowed_days"] = list(self.allowed_days)
        if self.allowed_windows:
            data["allowed_windows"] = [item.to_dict() for item in self.allowed_windows]
        if self.start_date:
            data["start_date"] = self.start_date
        if self.end_date:
            data["end_date"] = self.end_date
        return data


@dataclass
class FixedActivity:
    id: str
    name: str
    start_time: str
    end_time: str
    date: Optional[str] = None
    recurrence: Optional[RecurrenceRule] = None
    day_time_windows: dict[str, TimeInterval] = field(default_factory=dict)
    availability: Availability = field(default_factory=Availability)
    move_preferred_days: list[str] = field(default_factory=list)
    deadline: Optional[str] = None
    group_ids: list[str] = field(default_factory=list)
    scheduling_policy: SchedulingPolicy = SchedulingPolicy.FIXED
    status: ActivityStatus = ActivityStatus.ACTIVE
    priority: Priority = Priority.NORMAL
    metadata: dict[str, Any] = field(default_factory=dict)
    type: ActivityType = field(default=ActivityType.FIXED, init=False)

    def to_dict(self) -> dict:
        data: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.type.value,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "status": self.status.value,
            "priority": self.priority.value,
        }
        if self.date:
            data["date"] = self.date
        if self.recurrence:
            data["recurrence"] = self.recurrence.to_dict()
        if self.day_time_windows:
            data["day_time_windows"] = {
                day: interval.to_dict()
                for day, interval in self.day_time_windows.items()
            }
        if self.availability.to_dict():
            data["availability"] = self.availability.to_dict()
        if self.move_preferred_days:
            data["move_preferred_days"] = list(self.move_preferred_days)
        if self.deadline:
            data["deadline"] = self.deadline
        if self.group_ids:
            data["group_ids"] = list(self.group_ids)
        if self.scheduling_policy != SchedulingPolicy.FIXED:
            data["scheduling_policy"] = self.scheduling_policy.value
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data


@dataclass
class FlexibleActivity:
    id: str
    name: str
    quota: Quota
    session: SessionConstraints
    availability: Availability = field(default_factory=Availability)
    priority: Priority = Priority.NORMAL
    required: bool = True
    deadline: Optional[str] = None
    group_ids: list[str] = field(default_factory=list)
    scheduling_policy: SchedulingPolicy = SchedulingPolicy.FLEXIBLE
    status: ActivityStatus = ActivityStatus.ACTIVE
    metadata: dict[str, Any] = field(default_factory=dict)
    type: ActivityType = field(default=ActivityType.FLEXIBLE, init=False)

    def to_dict(self) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "type": self.type.value,
            "quota": self.quota.to_dict(),
            "session": self.session.to_dict(),
            "availability": self.availability.to_dict(),
            "priority": self.priority.value,
            "required": self.required,
            "status": self.status.value,
        }
        if self.deadline:
            data["deadline"] = self.deadline
        if self.group_ids:
            data["group_ids"] = list(self.group_ids)
        if self.scheduling_policy != SchedulingPolicy.FLEXIBLE:
            data["scheduling_policy"] = self.scheduling_policy.value
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data


@dataclass
class DueEvent:
    id: str
    name: str
    start_date: str
    due_date: str
    importance: Importance = Importance.NORMAL
    children: list[str] = field(default_factory=list)
    status: ActivityStatus = ActivityStatus.ACTIVE
    metadata: dict[str, Any] = field(default_factory=dict)
    type: ActivityType = field(default=ActivityType.EVENT, init=False)
    event_kind: EventKind = field(default=EventKind.DUE, init=False)

    def to_dict(self) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "type": self.type.value,
            "event_kind": self.event_kind.value,
            "start_date": self.start_date,
            "due_date": self.due_date,
            "importance": self.importance.value,
            "children": list(self.children),
            "status": self.status.value,
        }
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data


@dataclass
class AtEvent:
    id: str
    name: str
    datetime: str
    importance: Importance = Importance.NORMAL
    reminder_settings: dict[str, Any] = field(default_factory=dict)
    status: ActivityStatus = ActivityStatus.ACTIVE
    metadata: dict[str, Any] = field(default_factory=dict)
    type: ActivityType = field(default=ActivityType.EVENT, init=False)
    event_kind: EventKind = field(default=EventKind.AT, init=False)

    def to_dict(self) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "type": self.type.value,
            "event_kind": self.event_kind.value,
            "datetime": self.datetime,
            "importance": self.importance.value,
            "reminder_settings": dict(self.reminder_settings),
            "status": self.status.value,
        }
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data


@dataclass
class ActivityException:
    id: str
    target_activity_id: str
    occurrence_date: str
    action: OccurrenceAction
    replacement_time: Optional[TimeInterval] = None
    replacement_date: Optional[str] = None
    type: ActivityType = field(default=ActivityType.EXCEPTION, init=False)

    def to_dict(self) -> dict:
        data: dict[str, Any] = {
            "id": self.id,
            "type": self.type.value,
            "target_activity_id": self.target_activity_id,
            "occurrence_date": self.occurrence_date,
            "action": self.action.value,
        }
        if self.replacement_time:
            data["replacement_time"] = self.replacement_time.to_dict()
        if self.replacement_date:
            data["replacement_date"] = self.replacement_date
        return data


@dataclass
class Relationship:
    parent_id: str
    child_id: str
    kind: str = "contains"

    def to_dict(self) -> dict:
        return {"parent_id": self.parent_id, "child_id": self.child_id, "kind": self.kind}


@dataclass
class CalendarDocument:
    activities: list[FixedActivity | FlexibleActivity | DueEvent | AtEvent] = field(
        default_factory=list
    )
    exceptions: list[ActivityException] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    version: int = 2

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "activities": [item.to_dict() for item in self.activities],
            "exceptions": [item.to_dict() for item in self.exceptions],
            "relationships": [item.to_dict() for item in self.relationships],
        }


Activity = FixedActivity | FlexibleActivity | DueEvent | AtEvent


def _time_interval_from_dict(data: dict) -> TimeInterval:
    return TimeInterval(start_time=data["start_time"], end_time=data["end_time"])


def _availability_from_dict(data: dict) -> Availability:
    return Availability(
        allowed_days=list(data.get("allowed_days", [])),
        allowed_windows=[
            _time_interval_from_dict(item)
            for item in data.get("allowed_windows", [])
        ],
        start_date=data.get("start_date"),
        end_date=data.get("end_date"),
    )


def _recurrence_from_dict(data: dict) -> RecurrenceRule:
    interval = data.get("time_interval")
    return RecurrenceRule(
        type=RecurrenceType(data["type"]),
        start_date=data.get("start_date"),
        end_date=data.get("end_date"),
        weekdays=list(data.get("weekdays", [])),
        month_dates=list(data.get("month_dates", [])),
        month=data.get("month"),
        month_day=data.get("month_day"),
        count=data.get("count"),
        except_days=list(data.get("except_days", [])),
        time_interval=_time_interval_from_dict(interval) if interval else None,
    )


def activity_from_dict(data: dict) -> Activity:
    activity_type = ActivityType(data["type"])
    if activity_type == ActivityType.FIXED:
        return FixedActivity(
            id=data["id"],
            name=data["name"],
            start_time=data["start_time"],
            end_time=data["end_time"],
            date=data.get("date"),
            recurrence=_recurrence_from_dict(data["recurrence"])
            if data.get("recurrence")
            else None,
            day_time_windows={
                day: _time_interval_from_dict(interval)
                for day, interval in data.get("day_time_windows", {}).items()
            },
            availability=_availability_from_dict(data.get("availability", {})),
            move_preferred_days=list(data.get("move_preferred_days", [])),
            deadline=data.get("deadline"),
            group_ids=list(data.get("group_ids", [])),
            scheduling_policy=SchedulingPolicy(
                data.get("scheduling_policy", SchedulingPolicy.FIXED.value)
            ),
            status=ActivityStatus(data.get("status", "active")),
            metadata=dict(data.get("metadata", {})),
        )
    if activity_type == ActivityType.FLEXIBLE:
        quota = data["quota"]
        session = data["session"]
        availability = data.get("availability", {})
        return FlexibleActivity(
            id=data["id"],
            name=data["name"],
            quota=Quota(
                min=quota["min"],
                max=quota["max"],
                period=QuotaPeriod(quota["period"]),
                start_date=quota.get("start_date"),
                end_date=quota.get("end_date"),
            ),
            session=SessionConstraints(min=session["min"], max=session["max"]),
            availability=_availability_from_dict(availability),
            priority=Priority(data.get("priority", "normal")),
            required=data.get("required", True),
            deadline=data.get("deadline"),
            group_ids=list(data.get("group_ids", [])),
            scheduling_policy=SchedulingPolicy(
                data.get("scheduling_policy", SchedulingPolicy.FLEXIBLE.value)
            ),
            status=ActivityStatus(data.get("status", "active")),
            metadata=dict(data.get("metadata", {})),
        )
    if activity_type == ActivityType.EVENT:
        kind = EventKind(data["event_kind"])
        if kind == EventKind.DUE:
            return DueEvent(
                id=data["id"],
                name=data["name"],
                start_date=data["start_date"],
                due_date=data["due_date"],
                importance=Importance(data.get("importance", "normal")),
                children=list(data.get("children", [])),
                status=ActivityStatus(data.get("status", "active")),
                metadata=dict(data.get("metadata", {})),
            )
        return AtEvent(
            id=data["id"],
            name=data["name"],
            datetime=data["datetime"],
            importance=Importance(data.get("importance", "normal")),
            reminder_settings=dict(data.get("reminder_settings", {})),
            status=ActivityStatus(data.get("status", "active")),
            metadata=dict(data.get("metadata", {})),
        )
    raise DomainValidationError(f"Unsupported activity type: {activity_type.value}")


def exception_from_dict(data: dict) -> ActivityException:
    replacement_time = data.get("replacement_time")
    return ActivityException(
        id=data["id"],
        target_activity_id=data["target_activity_id"],
        occurrence_date=data["occurrence_date"],
        action=OccurrenceAction(data["action"]),
        replacement_time=_time_interval_from_dict(replacement_time)
        if replacement_time
        else None,
        replacement_date=data.get("replacement_date"),
    )


def calendar_document_from_dict(data: dict) -> CalendarDocument:
    if data.get("version") != 2:
        raise DomainValidationError("A v2 calendar document must have version 2.")
    return CalendarDocument(
        activities=[activity_from_dict(item) for item in data.get("activities", [])],
        exceptions=[
            exception_from_dict(item) for item in data.get("exceptions", [])
        ],
        relationships=[
            Relationship(
                parent_id=item["parent_id"],
                child_id=item["child_id"],
                kind=item.get("kind", "contains"),
            )
            for item in data.get("relationships", [])
        ],
        version=2,
    )


DOMAIN_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "version": {"const": 2},
        "activities": {"type": "array", "items": {"type": "object"}},
        "exceptions": {"type": "array", "items": {"type": "object"}},
        "relationships": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["version", "activities", "exceptions", "relationships"],
}


def validate_calendar_document(document: CalendarDocument) -> None:
    """Validate a v2 document and its cross-object invariants."""
    try:
        _jsonschema_validate(instance=document.to_dict(), schema=DOMAIN_SCHEMA)
    except ValidationError as error:
        raise DomainValidationError(error.message) from None

    activity_ids = {item.id for item in document.activities}
    if len(activity_ids) != len(document.activities):
        raise DomainValidationError("Activity IDs must be unique.")

    exception_ids = {item.id for item in document.exceptions}
    if len(exception_ids) != len(document.exceptions):
        raise DomainValidationError("Exception IDs must be unique.")

    for item in document.activities:
        if isinstance(item, FixedActivity):
            if item.date is None and item.recurrence is None:
                raise DomainValidationError(
                    f"Fixed activity '{item.id}' requires a date or recurrence."
                )
            if not _valid_time(item.start_time) or not _valid_time(item.end_time):
                raise DomainValidationError(
                    f"Fixed activity '{item.id}' has an invalid time interval."
                )
            if item.date:
                _require_date(item.date, f"Fixed activity '{item.id}' date")
            if item.recurrence:
                _validate_recurrence(item.recurrence, item.id)
            if item.scheduling_policy not in SchedulingPolicy:
                raise DomainValidationError(
                    f"Fixed activity '{item.id}' has an invalid scheduling policy."
                )
            for day, interval in item.day_time_windows.items():
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}:
                    raise DomainValidationError(
                        f"Fixed activity '{item.id}' has an invalid weekday '{day}'."
                    )
                _validate_time_interval(interval, item.id)
            _validate_availability(item.availability, item.id)
            if item.deadline:
                _require_datetime(item.deadline, f"Fixed activity '{item.id}' deadline")
        elif isinstance(item, FlexibleActivity):
            if item.scheduling_policy not in SchedulingPolicy:
                raise DomainValidationError(
                    f"Flexible activity '{item.id}' has an invalid scheduling policy."
                )
            if item.quota.min < 0 or item.quota.max < item.quota.min:
                raise DomainValidationError(
                    f"Flexible activity '{item.id}' has an invalid quota."
                )
            if item.session.min < 0 or item.session.max < item.session.min:
                raise DomainValidationError(
                    f"Flexible activity '{item.id}' has invalid session limits."
                )
            _validate_availability(item.availability, item.id)
            if item.deadline:
                _require_datetime(item.deadline, f"Flexible activity '{item.id}' deadline")
        elif isinstance(item, DueEvent):
            _require_date(item.start_date, f"Due event '{item.id}' start date")
            _require_date(item.due_date, f"Due event '{item.id}' due date")
            if item.due_date < item.start_date:
                raise DomainValidationError(
                    f"Due event '{item.id}' has a due date before its start date."
                )
        elif isinstance(item, AtEvent):
            _require_datetime(item.datetime, f"At event '{item.id}' datetime")

    exception_targets: set[tuple[str, str]] = set()
    for item in document.exceptions:
        if item.target_activity_id not in activity_ids:
            raise DomainValidationError(
                f"Exception '{item.id}' targets unknown activity "
                f"'{item.target_activity_id}'."
            )
        if item.action == OccurrenceAction.MOVE and item.replacement_date is None:
            raise DomainValidationError(
                f"Move exception '{item.id}' requires replacement_date."
            )
        if item.replacement_date:
            _require_date(item.replacement_date, f"Exception '{item.id}' replacement date")
        if item.action == OccurrenceAction.CHANGE_TIME and item.replacement_time is None:
            raise DomainValidationError(
                f"Change-time exception '{item.id}' requires replacement_time."
            )
        if item.replacement_time and (
            not _valid_time(item.replacement_time.start_time)
            or not _valid_time(item.replacement_time.end_time)
        ):
            raise DomainValidationError(
                f"Exception '{item.id}' has an invalid replacement time."
            )
        target = next(
            activity
            for activity in document.activities
            if activity.id == item.target_activity_id
        )
        if not isinstance(target, FixedActivity):
            raise DomainValidationError(
                f"Exception '{item.id}' targets a non-fixed activity."
            )
        _require_date(item.occurrence_date, f"Exception '{item.id}' occurrence date")
        if target.date:
            if item.occurrence_date != target.date:
                raise DomainValidationError(
                    f"Exception '{item.id}' does not target a real occurrence."
                )
        elif target.recurrence:
            from datetime import date
            from .resolver import recurrence_dates

            occurrence = date.fromisoformat(item.occurrence_date)
            matches = recurrence_dates(
                target.recurrence,
                occurrence,
                occurrence,
                occurrence,
            )
            if not any(value == occurrence for value in matches):
                raise DomainValidationError(
                    f"Exception '{item.id}' does not target a real occurrence."
                )
        key = (item.target_activity_id, item.occurrence_date)
        if key in exception_targets:
            raise DomainValidationError(
                f"Conflicting exceptions target '{item.target_activity_id}' "
                f"on {item.occurrence_date}."
            )
        exception_targets.add(key)

    relationship_children: set[str] = set()
    for item in document.relationships:
        if item.parent_id not in activity_ids or item.child_id not in activity_ids:
            raise DomainValidationError(
                f"Relationship '{item.parent_id}->{item.child_id}' targets "
                "an unknown activity."
            )
        parent = next(
            activity for activity in document.activities if activity.id == item.parent_id
        )
        child = next(
            activity for activity in document.activities if activity.id == item.child_id
        )
        if not isinstance(parent, DueEvent) or not isinstance(child, FlexibleActivity):
            raise DomainValidationError(
                "Relationships must connect a due event to a flexible activity."
            )
        if item.child_id in relationship_children:
            raise DomainValidationError(
                f"Flexible activity '{item.child_id}' belongs to multiple parents."
            )
        relationship_children.add(item.child_id)

    for item in document.activities:
        if isinstance(item, DueEvent):
            for child_id in item.children:
                child = next(
                    (
                        activity
                        for activity in document.activities
                        if activity.id == child_id
                    ),
                    None,
                )
                if child is None or not isinstance(child, FlexibleActivity):
                    raise DomainValidationError(
                        f"Due event '{item.id}' has invalid child '{child_id}'."
                    )


def _valid_time(value: str) -> bool:
    try:
        hour, minute = map(int, value.split(":"))
    except (AttributeError, ValueError):
        return False
    return 0 <= hour <= 23 and 0 <= minute <= 59


def _validate_time_interval(interval: TimeInterval, activity_id: str) -> None:
    if not _valid_time(interval.start_time) or not _valid_time(interval.end_time):
        raise DomainValidationError(
            f"Activity '{activity_id}' has an invalid time interval."
        )


def _validate_availability(availability: Availability, activity_id: str) -> None:
    allowed = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
    if not set(availability.allowed_days) <= allowed:
        raise DomainValidationError(
            f"Activity '{activity_id}' has invalid allowed days."
        )
    for interval in availability.allowed_windows:
        _validate_time_interval(interval, activity_id)


def _require_date(value: str, field_name: str) -> None:
    try:
        from datetime import date

        date.fromisoformat(value)
    except (AttributeError, ValueError):
        raise DomainValidationError(f"{field_name} must be YYYY-MM-DD.") from None


def _require_datetime(value: str, field_name: str) -> None:
    try:
        from datetime import datetime

        datetime.fromisoformat(value)
    except (AttributeError, ValueError):
        raise DomainValidationError(
            f"{field_name} must be an ISO date-time."
        ) from None


def _validate_recurrence(recurrence: RecurrenceRule, activity_id: str) -> None:
    if recurrence.start_date:
        _require_date(recurrence.start_date, f"Recurrence for '{activity_id}' start date")
    if recurrence.end_date:
        _require_date(recurrence.end_date, f"Recurrence for '{activity_id}' end date")
    if recurrence.start_date and recurrence.end_date:
        if recurrence.end_date < recurrence.start_date:
            raise DomainValidationError(
                f"Recurrence for '{activity_id}' ends before it starts."
            )
    if recurrence.count is not None and recurrence.count <= 0:
        raise DomainValidationError(
            f"Recurrence for '{activity_id}' count must be positive."
        )
    if recurrence.type == RecurrenceType.WEEKLY:
        allowed = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        if not recurrence.weekdays or not set(recurrence.weekdays) <= allowed:
            raise DomainValidationError(
                f"Weekly recurrence for '{activity_id}' has invalid weekdays."
            )
    if recurrence.except_days:
        allowed = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        if not set(recurrence.except_days) <= allowed:
            raise DomainValidationError(
                f"Recurrence for '{activity_id}' has invalid except days."
            )
    if recurrence.type == RecurrenceType.MONTHLY:
        if not recurrence.month_dates or any(
            day < 1 or day > 31 for day in recurrence.month_dates
        ):
            raise DomainValidationError(
                f"Monthly recurrence for '{activity_id}' has invalid month dates."
            )
    if recurrence.type == RecurrenceType.YEARLY:
        if recurrence.month is not None and not 1 <= recurrence.month <= 12:
            raise DomainValidationError(
                f"Yearly recurrence for '{activity_id}' has an invalid month."
            )
        if recurrence.month_day is not None and not 1 <= recurrence.month_day <= 31:
            raise DomainValidationError(
                f"Yearly recurrence for '{activity_id}' has an invalid month day."
            )
