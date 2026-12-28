from __future__ import annotations

from dataclasses import asdict
import json
from typing import Any

from .hub_nodes import HubNode, NodeError, NodeStatus

PROTOCOL_VERSION = 1


def build_node_status(
    node: HubNode,
    *,
    reachable: bool,
    health: dict[str, Any] | None = None,
    status: dict[str, Any] | None = None,
    error: NodeError | None = None,
) -> NodeStatus:
    return NodeStatus(
        protocol_version=PROTOCOL_VERSION,
        node=node,
        reachable=reachable,
        health=health,
        status=status,
        error=error,
    )


def node_status_to_json(status: NodeStatus) -> str:
    payload = asdict(status)
    payload["node"].pop("token", None)
    return json.dumps(payload, ensure_ascii=False, default=str)
