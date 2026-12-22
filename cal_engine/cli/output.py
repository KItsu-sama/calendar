"""Shared output formatting for the v2 CLI."""

from __future__ import annotations

import json
import sys


def _print_json(value: object) -> None:
    print(json.dumps(value, indent=2))


def _print_json_error(value: dict) -> None:
    print(json.dumps(value), file=sys.stderr)
