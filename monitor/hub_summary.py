from __future__ import annotations

from typing import Any

from .hub_nodes import HubNode
from .node_client import HttpNodeClient


def collect_nodes(nodes: list[HubNode]) -> dict[str, Any]:
    client = HttpNodeClient()
    rows = []
    for node in nodes:
        node_status = client.status(node)
        health = node_status.health or {}
        status = node_status.status or {}
        sample = status.get("sample")
        if not isinstance(sample, dict):
            sample = {}
        rows.append(
            {
                "name": node.name,
                "base_url": node.base_url,
                "ok": node_status.reachable and not node_status.error,
                "health": health,
                "monitor_state": health.get("monitor_state"),
                "gpu_count": sample.get("gpu_count"),
                "gpu_ids": sample.get("gpu_ids", []),
                "version": status.get("version"),
                "last_sample_timestamp": health.get("last_sample_timestamp"),
                "active_alert": status.get("active_alert"),
                "collector_errors": sample.get("collector_errors", {}),
                "notifier_health": status.get("notifier_health", {}),
                "platform_summary": status.get("platform_summary", {}),
                "error_code": node_status.error.code if node_status.error else None,
                "error": None if node_status.reachable and not node_status.error else (node_status.error.message if node_status.error else "unreachable"),
            }
        )
    return {"ok": all(row["ok"] for row in rows), "nodes": rows}
