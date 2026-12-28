from pathlib import Path

from monitor.commands import Command
from monitor.node_client import HttpNodeClient
from monitor.hub_nodes import HubNode, NodeError


def test_http_node_client_maps_command_result(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://node")
    monkeypatch.setattr("monitor.node_client.post_json", lambda node, path, payload: (True, {"ok": True}))
    result = HttpNodeClient().command(node, Command(name="alert.silence", payload={"mode": "1h"}, request_id="r1", source="test", actor="tester"))

    assert result.ok is True
    assert result.request_id == "r1"

def test_http_node_client_maps_http_auth_error(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://node")
    monkeypatch.setattr(
        "monitor.node_client.fetch_json",
        lambda node, path: (False, {"error": "HTTP 401 unauthorized"}),
    )

    assert HttpNodeClient().status(node).error == NodeError("AUTH_FAILED", "HTTP 401 unauthorized")


def test_http_node_client_classifies_invalid_status_json(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://node")
    monkeypatch.setattr(
        "monitor.node_client.fetch_json",
        lambda node, path: (True, {"protocol_version": 1, "ok": True}) if path.endswith("health") else (True, []),
    )

    assert HttpNodeClient().status(node).error == NodeError("INVALID_RESPONSE", "node response must be an object")

def test_http_node_client_maps_http_timeout_error(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://node")
    monkeypatch.setattr(
        "monitor.node_client.fetch_json",
        lambda node, path: (False, {"error": "HTTP timeout"}),
    )

    assert HttpNodeClient().status(node).error == NodeError("TIMEOUT", "HTTP timeout")
