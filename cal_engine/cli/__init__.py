"""Version 2 command-line interface."""

from __future__ import annotations

import sys

from .arguments import _v2_command_index
from .dispatch import _execute_command
from .errors import CLIError

__all__ = [
    "main",
    "CLIError",
]


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        return _execute_command(arguments)
    except CLIError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
