from __future__ import annotations

from dataclasses import dataclass
import concurrent.futures
from typing import Any, Iterable

from .hub_nodes import HubNode, NodeError, NodeStatus
from .node_client import NodeClient


@dataclass(frozen=True)
class AggregateResult:
    protocol_version: int
    nodes: tuple[NodeStatus, ...]

    @property
    def ok(self) -> bool:
        return bool(self.nodes) and all(item.reachable and item.error is None for item in self.nodes)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "protocol_version": self.protocol_version,
            "nodes": [
                {
                    "name": item.node.name,
                    "reachable": item.reachable,
                    "health": item.health,
                    "status": item.status,
                    "error": {"code": item.error.code, "message": item.error.message} if item.error else None,
                }
                for item in self.nodes
            ],
        }


@dataclass(frozen=True)
class AggregateReport:
    protocol_version: int
    results: tuple[NodeStatus, ...]
    deadline_seconds: float | None
    complete: bool

    @property
    def reachable_count(self) -> int:
        return sum(1 for result in self.results if result.reachable and result.error is None)

    @property
    def failed_count(self) -> int:
        return len(self.results) - self.reachable_count

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.failed_count == 0 and self.complete,
            "protocol_version": self.protocol_version,
            "complete": self.complete,
            "deadline_seconds": self.deadline_seconds,
            "reachable_count": self.reachable_count,
            "failed_count": self.failed_count,
        }


class NodeAggregator:
    def __init__(self, client: NodeClient, protocol_version: int = 1) -> None:
        self.client = client
        self.protocol_version = protocol_version

    def collect(self, nodes: Iterable[HubNode], deadline_seconds: float | None = None) -> AggregateResult:
        results = tuple(self.client.status(node) for node in nodes)
        return AggregateResult(self.protocol_version, results)


class DeadlineNodeAggregator(NodeAggregator):
    def collect_report(self, nodes: Iterable[HubNode], deadline_seconds: float | None = None) -> AggregateReport:
        node_list = list(nodes)
        timeout = max(0.001, deadline_seconds) if deadline_seconds is not None else None
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(node_list))) as executor:
            futures = {executor.submit(self.client.status, node): node for node in node_list}
            results = []
            for future, node in futures.items():
                try:
                    results.append(future.result(timeout=timeout))
                except concurrent.futures.TimeoutError:
                    results.append(NodeStatus(self.protocol_version, node, False, error=NodeError("TIMEOUT", "node deadline exceeded")))
        return AggregateReport(self.protocol_version, tuple(results), deadline_seconds, all(result.error is None for result in results))
