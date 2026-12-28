from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _parse_history_timestamp(value: str) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _history_metric_values(point: dict[str, Any], metric: str, gpu: int | None = None) -> list[float]:
    values: list[float] = []
    for item in point.get("gpus", []):
        if gpu is not None and item.get("index") != gpu:
            continue
        value = item.get(metric)
        if isinstance(value, (int, float)):
            values.append(float(value))
    return values


def aggregate_history_points(
    points: list[dict[str, Any]],
    *,
    metric: str,
    bucket_seconds: int,
    agg: str,
    gpu: int | None = None,
) -> list[dict[str, Any]]:
    if bucket_seconds <= 0:
        raise ValueError("bucket_seconds must be positive")
    aggregation = agg.lower()
    if aggregation not in {"avg", "min", "max", "count"}:
        raise ValueError("agg must be one of avg, min, max, count")
    buckets: dict[int, list[float]] = {}
    for point in points:
        timestamp = _parse_history_timestamp(str(point.get("timestamp") or ""))
        if timestamp is None:
            continue
        values = _history_metric_values(point, metric, gpu=gpu)
        if not values:
            continue
        bucket_start = int(timestamp // bucket_seconds) * bucket_seconds
        buckets.setdefault(bucket_start, []).extend(values)
    result: list[dict[str, Any]] = []
    for bucket_start in sorted(buckets):
        values = buckets[bucket_start]
        if aggregation == "count":
            value = float(len(values))
        elif aggregation == "min":
            value = min(values)
        elif aggregation == "max":
            value = max(values)
        else:
            value = sum(values) / len(values)
        result.append(
            {
                "bucket_start": datetime.fromtimestamp(bucket_start, tz=timezone.utc).isoformat(),
                "bucket_seconds": bucket_seconds,
                "metric": metric,
                "agg": aggregation,
                "value": value,
                "count": len(values),
            }
        )
    return result
