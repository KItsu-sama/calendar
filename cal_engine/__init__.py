"""Calendar scheduling engine."""

__version__ = "v0.3"


from .core.models import (
    ActivityRule,
    CalendarException,
    Flexibility,
    Priority,
    Recurrence,
    RecurrenceType,
    ExceptionAction,
    TimeConstraints,
    TimeWindow,
    MoveOptions,
    validate_activity_rule,
    validate_calendar_exception,
)
from .core.parser import parse_command, CommandParseError
from .core.resolver import ScheduleResolver, Interval
from .conflict.conflict import (
    find_overlapping_intervals,
    resolve_conflict_locally,
    LocalSolveResult,
    ProposedChange,
)
from .conflict.ai_escalation import (
    build_conflict_prompt,
    parse_llm_response,
    escalate_to_ai,
    LLMClient,
    MockLLMClient,
    AIEscalationResult,
    LLMResponseError,
    AI_RESPONSE_SCHEMA,
)
from .core.models import (
    ACTIVITY_RULE_SCHEMA,
    CALENDAR_EXCEPTION_SCHEMA,
    activity_rule_from_dict,
    calendar_exception_from_dict,
)
from .core.parser import parse_day_date, parse_dm_date, parse_time_range
from .core.storage import CalendarState, StorageError
from .core.operations import (
    OperationError,
    OperationResult,
    add_activity,
    apply_schedule_changes,
    change_activity,
    create_exception,
    first_occurrence,
    preview_activity,
    remove_activity,
)
from .core.transactions import (
    TransactionError,
    TransactionLog,
    TransactionRecord,
    canonical_json,
    digest_schedule_state,
    digest_state,
    schedule_state_snapshot,
)
from .conflict.resolution import ResolutionEngine, ResolutionError, ResolutionOutcome
from .core.transactional_persistence import (
    CoordinatedStore,
    FileVersion,
    PersistenceError,
    RecoveryError,
    TransactionError,
    TransactionRecord,
    ValidationError,
)


__all__ = [
    "__version__",
    "ActivityRule",
    "CalendarException",
    "Flexibility",
    "Priority",
    "Recurrence",
    "RecurrenceType",
    "ExceptionAction",
    "TimeConstraints",
    "TimeWindow",
    "MoveOptions",
    "validate_activity_rule",
    "validate_calendar_exception",
    "parse_command",
    "CommandParseError",
    "ScheduleResolver",
    "Interval",
    "find_overlapping_intervals",
    "resolve_conflict_locally",
    "LocalSolveResult",
    "ProposedChange",
    "build_conflict_prompt",
    "parse_llm_response",
    "escalate_to_ai",
    "LLMClient",
    "MockLLMClient",
    "AIEscalationResult",
    "LLMResponseError",
    "AI_RESPONSE_SCHEMA",
    "ACTIVITY_RULE_SCHEMA",
    "CALENDAR_EXCEPTION_SCHEMA",
    "activity_rule_from_dict",
    "calendar_exception_from_dict",
    "parse_day_date",
    "parse_dm_date",
    "parse_time_range",
    "CalendarState",
    "StorageError",
    "OperationError",
    "OperationResult",
    "add_activity",
    "apply_schedule_changes",
    "change_activity",
    "create_exception",
    "first_occurrence",
    "preview_activity",
    "remove_activity",
    "TransactionError",
    "TransactionLog",
    "TransactionRecord",
    "canonical_json",
    "digest_schedule_state",
    "digest_state",
    "schedule_state_snapshot",
    "ResolutionEngine",
    "ResolutionError",
    "ResolutionOutcome",
    "CoordinatedStore",
    "FileVersion",
    "PersistenceError",
    "RecoveryError",
    "TransactionError",
    "TransactionRecord",
    "ValidationError",
]
