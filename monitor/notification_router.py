from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class Notifier(Protocol):
    def send(self, subject: str, body: str) -> None: ...


@dataclass(frozen=True)
class DeliveryReport:
    attempted: tuple[str, ...]
    delivered: tuple[str, ...]
    failures: tuple[str, ...]


class NotificationRouter:
    def __init__(self, notifiers: dict[str, Notifier]) -> None:
        self.notifiers = notifiers

    def deliver(self, subject: str, body: str, channels: list[str]) -> DeliveryReport:
        attempted: list[str] = []
        delivered: list[str] = []
        failures: list[str] = []
        for channel in channels:
            attempted.append(channel)
            notifier = self.notifiers.get(channel)
            if notifier is None:
                failures.append(channel)
                continue
            try:
                notifier.send(subject, body)
                delivered.append(channel)
                break
            except Exception:  # noqa: BLE001
                failures.append(channel)
        return DeliveryReport(tuple(attempted), tuple(delivered), tuple(failures))
