from __future__ import annotations

import json
from pathlib import Path

from monitor.node_client import HttpNodeClient
from monitor.hub_nodes import HubNode, NodeError
from monitor.protocol_validator import validate_node_payload


def test_http_node_client_classifies_auth_and_timeout_payloads(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://node")
    monkeypatch.setattr("monitor.node_client.fetch_json", lambda node, path: (False, {"error": "HTTP 401 unauthorized"}))
    assert HttpNodeClient().status(node).error == NodeError("AUTH_FAILED", "HTTP 401 unauthorized")

    monkeypatch.setattr("monitor.node_client.fetch_json", lambda node, path: (False, {"error": "request timeout"}))
    assert HttpNodeClient().status(node).error == NodeError("TIMEOUT", "request timeout")
def test_node_protocol_fixture_is_json_serializable(tmp_path: Path) -> None:
    fixture = {
        "protocol_version": 1,
        "ok": True,
        "health": {"ready": True, "version": "0.2.0"},
        "status": {"monitor_state": "ACTIVE", "sample": {"gpu_count": 1}},
        "history": {"points": []},
        "events": {"events": []},
    }
    path = tmp_path / "node-response.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")
    loaded = json.loads(path.read_text(encoding="utf-8"))

    assert validate_node_payload(loaded) is None
    assert loaded["health"]["ready"] is True
    assert loaded["status"]["sample"]["gpu_count"] == 1
