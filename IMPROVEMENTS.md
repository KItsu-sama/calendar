## New issues found in this rescan

21. `add_events.py:118` reads `act.time_constraints.fixed_interval` on a canonical
    `FixedActivity` (that field only exists in legacy `core/models.py`) -> AttributeError.
    Also hardcoded `D:\cal-engine (1)\...` path and a fixed `2026-12-25` date.
22. Manual `HH:MM` `.split(":")` parsing in 5 places (`parser.py:122`, `add_events.py:29`,
    `availability.py:23`, `domain.py:658`, `time_utils.py:25`) instead of a shared parser.
23. `scheduling/review.py:digest()` truncates SHA-256 to 16 hex chars and re-implements
    canonical JSON, inconsistent with the full SHA-256 elsewhere.
24. `scheduling/derive.py` `_on_day`/`_window` duplicate `resolver.recurrence_dates`
    logic in a separate divergent implementation.
25. `cli/special.py` is an empty dead stub (5 lines, only a docstring).
26. `temp_fix.py` rewrites `cli/mutations.py` with a no-op (`old1 == new1`) and
    hardcoded absolute paths; `add_events.py` also hardcodes absolute paths.

