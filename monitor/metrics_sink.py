from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .runtime_metrics import RuntimeMetrics


@dataclass
class MetricsSink:
    metrics: RuntimeMetrics

    def update(self, runtime: dict[str, Any]) -> None:
        if "notify_enabled" in runtime:
            self.metrics.notify_enabled.set(1 if runtime["notify_enabled"] else 0)
        if "consecutive_failures" in runtime:
            self.metrics.consecutive_failures.set(int(runtime["consecutive_failures"]))
