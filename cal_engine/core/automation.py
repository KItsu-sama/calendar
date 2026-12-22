"""Automation state persistence.

Automations are reactive scheduling triggers (when condition holds, run action).
They live outside calendar content: an automation never modifies activities,
rules, or exceptions directly -- it only records intent. This keeps
``automation`` responsibilities distinct from ``activity``, ``rule``, and
``exception``.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class AutomationError(ValueError):
    """An automation cannot be added, enabled, disabled, or removed."""


@dataclass
class Automation:
    id: str
    trigger: dict[str, Any]
    action: dict[str, Any]
    enabled: bool = True
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "trigger": dict(self.trigger),
            "action": dict(self.action),
            "enabled": self.enabled,
            "created_at": self.created_at,
        }


@dataclass
class AutomationState:
    automations: list[Automation] = field(default_factory=list)
    path: str | Path = "automations.json"

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        ids = [item.id for item in self.automations]
        if len(ids) != len(set(ids)):
            raise AutomationError("Automation IDs must be unique.")

    def get_automation(self, automation_id: str) -> Automation | None:
        return next(
            (item for item in self.automations if item.id == automation_id), None
        )

    def require_automation(self, automation_id: str) -> Automation:
        automation = self.get_automation(automation_id)
        if automation is None:
            raise AutomationError(f"Unknown automation '{automation_id}'.")
        return automation

    def add_automation(self, automation: Automation) -> None:
        if self.get_automation(automation.id) is not None:
            raise AutomationError(f"Automation '{automation.id}' already exists.")
        candidate = AutomationState(
            automations=[*self.automations, automation], path=self.path
        )
        candidate._validate()
        self.automations = candidate.automations

    def set_enabled(self, automation_id: str, enabled: bool) -> Automation:
        automation = self.require_automation(automation_id)
        candidate = AutomationState(
            automations=[
                Automation(
                    id=item.id,
                    trigger=dict(item.trigger),
                    action=dict(item.action),
                    enabled=enabled if item.id == automation_id else item.enabled,
                    created_at=item.created_at,
                )
                for item in self.automations
            ],
            path=self.path,
        )
        candidate._validate()
        self.automations = candidate.automations
        return self.require_automation(automation_id)

    def remove_automation(self, automation_id: str) -> Automation:
        automation = self.require_automation(automation_id)
        candidate = AutomationState(
            automations=[
                item for item in self.automations if item.id != automation_id
            ],
            path=self.path,
        )
        candidate._validate()
        self.automations = candidate.automations
        return automation

    def to_dict(self) -> dict:
        return {
            "automations": [item.to_dict() for item in self.automations],
        }

    @classmethod
    def from_dict(cls, data: dict, path: str | Path = "automations.json") -> "AutomationState":
        try:
            return cls(
                automations=[
                    Automation(
                        id=item["id"],
                        trigger=dict(item.get("trigger", {})),
                        action=dict(item.get("action", {})),
                        enabled=bool(item.get("enabled", True)),
                        created_at=item.get(
                            "created_at", datetime.now(timezone.utc).isoformat()
                        ),
                    )
                    for item in data.get("automations", [])
                ],
                path=path,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise AutomationError(f"Invalid automation document: {error}") from None

    @classmethod
    def load(cls, path: str | Path) -> "AutomationState":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise AutomationError(
                f"Could not load automations '{path}': {error}"
            ) from None
        return cls.from_dict(data, path=path)

    def save(self, path: str | Path | None = None) -> None:
        destination = Path(path or self.path)
        temporary_path: str | None = None
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary_path = tempfile.mkstemp(
                suffix=".tmp", dir=str(destination.parent), prefix="automations_"
            )
            os.close(fd)
            with open(temporary_path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n")
            os.replace(temporary_path, destination)
            temporary_path = None
        except OSError as error:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
            raise AutomationError(f"Could not save automations '{destination}': {error}") from None
