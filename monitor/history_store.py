from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .runtime_history import aggregate_history_points


@dataclass
class HistoryStore:
    path: Path
    points: list[dict[str, Any]]

    def append(self, point: dict[str, Any]) -> None:
        self.points.append(dict(point))

    def query(self, *, limit: int = 240, metric: str = "utilization_gpu", bucket_seconds: int | None = None, agg: str = "avg") -> dict[str, Any]:
        selected = self.points[-max(1, limit):]
        result: dict[str, Any] = {"ok": True, "points": selected, "events": []}
        if bucket_seconds is not None:
            result["aggregate"] = aggregate_history_points(selected, metric=metric, bucket_seconds=bucket_seconds, agg=agg)
        return result
