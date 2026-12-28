from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol


def training_summary(training: Mapping[str, object]) -> list[str]:
    # Never forward filesystem paths or process details to notification channels.
    lines = [
        f"training_status: {training.get('status', 'UNKNOWN')}",
        f"training_source: {training.get('source', 'unknown')}",
    ]
    age = training.get("heartbeat_age_seconds")
    if isinstance(age, (int, float)):
        lines.append(f"heartbeat_age_seconds: {age:.1f}")
    return lines


@dataclass(frozen=True)
class NotificationEvent:
    alert_key: str
    status: str
    training: Mapping[str, object]
    message: str


class NotificationTemplate(Protocol):
    def render(self, event: NotificationEvent) -> tuple[str, str]: ...


class TrainingNotificationTemplate:
    def render(self, event: NotificationEvent) -> tuple[str, str]:
        subject = f"[GPU Monitor] {event.alert_key}"
        body = "\n".join([f"status: {event.status}", *training_summary(event.training), "", event.message])
        return subject, body
