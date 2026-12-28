from __future__ import annotations

from typing import Any

from .hub_nodes import HubNode
from .node_client import NodeClient
from .node_protocol import PROTOCOL_VERSION


class NodeRegistry:
    def __init__(self, nodes: list[HubNode]) -> None:
        self._nodes = tuple(nodes)

    @property
    def protocol_version(self) -> int:
        return PROTOCOL_VERSION

    def all(self) -> tuple[HubNode, ...]:
        return self._nodes

    def get(self, name: str) -> HubNode | None:
        needle = name.strip().lower()
        return next((node for node in self._nodes if node.name.lower() == needle), None)

    def names(self) -> tuple[str, ...]:
        return tuple(node.name for node in self._nodes)
