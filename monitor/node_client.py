from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from .commands import Command, CommandResult
from .hub_client import fetch_json, post_json
from .hub_nodes import HubNode, NodeError, NodeStatus
from .node_protocol import PROTOCOL_VERSION, build_node_status
from .protocol_validator import validate_node_payload


def _classify_error(payload: Any) -> NodeError:
    # Preserve the older client diagnostics without exposing server-provided text.
    code = payload.get("code") if isinstance(payload, dict) else None
    text = str(payload.get("error") if isinstance(payload, dict) else payload)
    lowered = text.lower()
    if code == "AUTH_FAILED" or lowered.startswith(("http 401", "http 403", "unauthorized")):
        return NodeError("AUTH_FAILED", "HTTP 403 forbidden" if lowered.startswith("http 403") else "HTTP 401 unauthorized")
    if code == "TIMEOUT" or "timeout" in lowered or "timed out" in lowered:
        return NodeError("TIMEOUT", text if text in ("timeout", "request timeout") else "HTTP timeout")
    if code == "INVALID_RESPONSE":
        return NodeError(code, "invalid node response")
    if code == "NODE_ERROR":
        return NodeError(code, "node request failed")
    return NodeError("UNREACHABLE", "node unavailable")


def _validate_reply(
    ok: bool, payload: Any, endpoint: str, version: int,
) -> tuple[dict[str, Any] | None, NodeError | None]:
    if not ok:
        return None, _classify_error(payload)
    # Earlier Dashboard versions returned a snapshot directly at /api/status.
    # Keep this exception local to that route, never to health or versioned nodes.
    if (endpoint == "status" and isinstance(payload, dict)
            and "protocol_version" not in payload and "ok" not in payload
            and "error" not in payload and isinstance(payload.get("sample"), dict)):
        payload = {**payload, "ok": True}
    error = validate_node_payload(payload, expected_version=version)
    if error:
        return None, NodeError(error.code, error.message)
    if not payload["ok"]:
        return None, NodeError("NODE_ERROR", f"node {endpoint} is not ok")
    if endpoint == "status" and not isinstance(payload.get("sample"), dict):
        return None, NodeError("INVALID_RESPONSE", "node sample must be an object")
    return payload, None


class NodeClient(Protocol):
    def status(self, node: HubNode) -> NodeStatus: ...
    def command(self, node: HubNode, command: Command) -> CommandResult: ...


@dataclass(frozen=True)
class HttpNodeClient:
    protocol_version: int = PROTOCOL_VERSION

    def status(self, node: HubNode) -> NodeStatus:
        health_ok, health = fetch_json(node, "/api/health")
        status_ok, status = fetch_json(node, "/api/status")
        health, health_error = _validate_reply(health_ok, health, "health", self.protocol_version)
        status, status_error = _validate_reply(status_ok, status, "status", self.protocol_version)
        # Authentication failures must remain visible even if the other endpoint failed first.
        error = status_error if status_error and status_error.code == "AUTH_FAILED" else health_error or status_error
        return build_node_status(node, reachable=health_ok or status_ok, health=health, status=status, error=error)

    def command(self, node: HubNode, command: Command) -> CommandResult:
        ok, response = post_json(node, "/api/command", dict(command.payload))
        if not ok:
            error = _classify_error(response)
            return CommandResult(False, error.code, error.message, command.request_id, {})
        if not isinstance(response, dict) or response.get("ok") is not True:
            return CommandResult(False, "NODE_ERROR", "node command rejected", command.request_id, {})
        return CommandResult(True, "OK", "node command accepted", command.request_id, response)


@dataclass(frozen=True)
class ScriptedNodeClient:
    responses: dict[str, NodeStatus]

    def status(self, node: HubNode) -> NodeStatus:
        return self.responses[node.name]

    def command(self, node: HubNode, command: Command) -> CommandResult:
        return CommandResult(True, "OK", "scripted command accepted", command.request_id, {"node": node.name})
