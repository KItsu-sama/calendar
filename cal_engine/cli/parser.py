"""Re-export of the command-parser helpers from ``cal_engine.core.parser``.

Kept so existing package modules (``ui``, ``scheduling.batch``, ``conflict``)
that import from ``cal_engine.cli.parser`` keep working. The v2 CLI modules
do not use these legacy grammar helpers.
"""

from __future__ import annotations

from ..core.parser import (
    CommandParseError,
    PRIMARY_FLAGS,
    parse_batch_schedule,
    parse_command,
    parse_day_date,
    parse_dm_date,
    parse_time_range,
)

__all__ = [
    "CommandParseError",
    "PRIMARY_FLAGS",
    "parse_batch_schedule",
    "parse_command",
    "parse_day_date",
    "parse_dm_date",
    "parse_time_range",
]
