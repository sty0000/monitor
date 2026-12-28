from __future__ import annotations

from collections import deque
from typing import Any

from .hub_protocol import normalize_hub_event

MAX_HUB_EVENTS = 500


class HubEventStore:
    def __init__(self, max_events: int = MAX_HUB_EVENTS) -> None:
        self.events: deque[dict[str, Any]] = deque(maxlen=max_events)
        self.event_ids: set[str] = set()

    def add(self, raw: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        event = normalize_hub_event(raw)
        event_id = str(event["event_id"])
        if event_id in self.event_ids:
            return False, event
        if len(self.events) == self.events.maxlen and self.events:
            oldest = self.events[-1]
            self.event_ids.discard(str(oldest.get("event_id") or ""))
        self.events.appendleft(event)
        self.event_ids.add(event_id)
        return True, event

    def list(self, limit: int = 100) -> list[dict[str, Any]]:
        safe_limit = max(0, min(limit, len(self.events)))
        return list(self.events)[:safe_limit]
