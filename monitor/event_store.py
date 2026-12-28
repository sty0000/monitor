from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .runtime_events import append_runtime_event, persist_runtime_event


@dataclass
class EventStore:
    path: Path
    events: list[dict[str, Any]]

    def append(self, event: dict[str, Any]) -> str:
        self.events.insert(0, dict(event))
        return persist_runtime_event(self.path, event, True)

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        return list(self.events[:max(0, limit)])
