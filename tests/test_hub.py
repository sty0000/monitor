from __future__ import annotations

from pathlib import Path

import pytest

from monitor import hub
from monitor.hub import HubNode, collect_nodes, create_app, execute_hub_command, load_hub_auth_token, load_nodes
from monitor.hub_nodes import NodeError, NodeStatus
from monitor.node_client import HttpNodeClient, ScriptedNodeClient
from monitor.node_aggregator import DeadlineNodeAggregator, NodeAggregator
from monitor.node_registry import NodeRegistry
from monitor.protocol_validator import validate_node_payload
from monitor.node_protocol import build_node_status, node_status_to_json


def test_node_registry_is_immutable_and_resolves_names() -> None:
    nodes = [HubNode(name="gpu-a", base_url="http://a"), HubNode(name="gpu-b", base_url="http://b")]
    registry = NodeRegistry(nodes)

    assert registry.names() == ("gpu-a", "gpu-b")
    assert registry.get("GPU-A") == nodes[0]
    assert registry.get("missing") is None
    assert registry.all() == tuple(nodes)


    node = HubNode(name="gpu-a", base_url="http://127.0.0.1:8090", token="secret")
    status = build_node_status(node, reachable=False, error=NodeError("TIMEOUT", "timeout"))
    payload = node_status_to_json(status)

    assert '"protocol_version": 1' in payload
    assert "secret" not in payload


    node = HubNode(name="gpu-a", base_url="http://127.0.0.1:8090")
    status = NodeStatus(protocol_version=1, node=node, reachable=False, error=NodeError("TIMEOUT", "request timed out"))

    assert status.protocol_version == 1
    assert status.error == NodeError("TIMEOUT", "request timed out")

def test_protocol_validator_classifies_version_and_shape_errors() -> None:
    assert validate_node_payload({"protocol_version": 2, "ok": True}).code == "PROTOCOL_MISMATCH"
    assert validate_node_payload({"protocol_version": 1}).code == "INVALID_RESPONSE"
    assert validate_node_payload({"protocol_version": 1, "ok": "yes"}).code == "INVALID_RESPONSE"
    assert validate_node_payload({"protocol_version": 1, "ok": True}) is None


def test_scripted_node_client_returns_versioned_status() -> None:
    node = HubNode(name="gpu-a", base_url="http://127.0.0.1:8090")
    status = build_node_status(node, reachable=True, health={"ok": True}, status={"state": "ACTIVE"})

    assert ScriptedNodeClient({"gpu-a": status}).status(node) == status


def test_http_node_client_classifies_unreachable(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://127.0.0.1:8090")
    monkeypatch.setattr("monitor.node_client.fetch_json", lambda node, path: (False, {"error": "timeout"}))

    result = HttpNodeClient().status(node)

    assert result.reachable is False
    assert result.error == NodeError("TIMEOUT", "timeout")


def test_http_node_client_classifies_auth_failure(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://127.0.0.1:8090")
    monkeypatch.setattr("monitor.node_client.fetch_json", lambda node, path: (False, {"error": "HTTP 401 unauthorized"}))

    result = HttpNodeClient().status(node)

    assert result.error == NodeError("AUTH_FAILED", "HTTP 401 unauthorized")


    node = HubNode(name="gpu-a", base_url="http://127.0.0.1:8090")
    monkeypatch.setattr(
        "monitor.node_client.fetch_json",
        lambda node, path: (True, {"protocol_version": 99, "ok": True}),
    )

    result = HttpNodeClient().status(node)

    assert result.error == NodeError("PROTOCOL_MISMATCH", "expected protocol version 1")


def test_http_node_client_classifies_invalid_response(monkeypatch) -> None:
    node = HubNode(name="gpu-a", base_url="http://127.0.0.1:8090")
    monkeypatch.setattr(
        "monitor.node_client.fetch_json",
        lambda node, path: (True, {"protocol_version": 1, "ok": "yes"}),
    )

    result = HttpNodeClient().status(node)

    assert result.error == NodeError("INVALID_RESPONSE", "node response ok must be boolean")


def test_deadline_node_aggregator_times_out_slow_client() -> None:
    import time

    class SlowClient(ScriptedNodeClient):
        def status(self, node):
            time.sleep(0.02)
            return super().status(node)

    node = HubNode(name="gpu-a", base_url="http://a")
    status = build_node_status(node, reachable=True, health={"ok": True}, status={})
    report = DeadlineNodeAggregator(SlowClient({"gpu-a": status})).collect_report([node], deadline_seconds=0.001)

    assert report.results[0].error is not None
    assert report.results[0].error.code == "TIMEOUT"


    node = HubNode(name="gpu-a", base_url="http://a")
    status = build_node_status(node, reachable=True, health={"ok": True}, status={})
    report = DeadlineNodeAggregator(ScriptedNodeClient({"gpu-a": status})).collect_report([node], deadline_seconds=2)

    assert report.complete is True
    assert report.reachable_count == 1
    assert report.failed_count == 0
    assert report.to_dict()["deadline_seconds"] == 2


    nodes = [HubNode(name="gpu-a", base_url="http://a"), HubNode(name="gpu-b", base_url="http://b")]
    statuses = {name: build_node_status(node, reachable=True, health={"ok": True}, status={}) for name, node in [(node.name, node) for node in nodes]}

    result = DeadlineNodeAggregator(ScriptedNodeClient(statuses)).collect_report(nodes, deadline_seconds=0)
    assert all(item.error is None for item in result.results)


    nodes = [
        HubNode(name="gpu-a", base_url="http://a"),
        HubNode(name="gpu-b", base_url="http://b"),
    ]
    statuses = {
        "gpu-a": build_node_status(nodes[0], reachable=True, health={"ok": True}, status={"state": "ACTIVE"}),
        "gpu-b": build_node_status(nodes[1], reachable=False, error=NodeError("TIMEOUT", "timeout")),
    }

    result = NodeAggregator(ScriptedNodeClient(statuses)).collect(nodes)

    assert result.ok is False
    assert [item.node.name for item in result.nodes] == ["gpu-a", "gpu-b"]
    assert result.as_dict()["nodes"][1]["error"]["code"] == "TIMEOUT"

def test_load_nodes_reads_yaml(tmp_path: Path) -> None:
    path = tmp_path / "nodes.yaml"
    path.write_text("nodes:\n  - name: a\n    base_url: http://127.0.0.1:8090\n    token: t\n", encoding="utf-8")

    nodes = load_nodes(path)

    assert nodes == [HubNode(name="a", base_url="http://127.0.0.1:8090", token="t", timeout_seconds=3.0)]


def test_load_nodes_rejects_unsafe_url(tmp_path: Path) -> None:
    path = tmp_path / "nodes.yaml"
    path.write_text("nodes:\n  - name: bad\n    base_url: file:///etc/passwd\n", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid node URL"):
        load_nodes(path)

def test_hub_app_serves_summary(monkeypatch) -> None:
    def fake_collect(nodes):
        return {"ok": True, "nodes": [{"name": "a", "ok": True}]}

    monkeypatch.setattr("monitor.hub.collect_nodes", fake_collect)
    app = create_app([HubNode(name="a", base_url="http://x")], auth_token="hub-secret")
    response = app.test_client().get("/api/summary", headers={"Authorization": "Bearer hub-secret"})

    assert response.status_code == 200
    assert response.get_json()["nodes"][0]["name"] == "a"


def test_hub_auth_token_and_alias_api(tmp_path: Path) -> None:
    nodes_path = tmp_path / "nodes.yaml"
    nodes_path.write_text("hub:\n  auth_token: secret\nnodes: []\n", encoding="utf-8")
    assert load_hub_auth_token(nodes_path) == "secret"

    client = create_app([], auth_token="secret").test_client()
    assert client.get("/api/hub/summary").status_code == 401
    response = client.get("/api/hub/summary", headers={"Authorization": "Bearer secret"})
    assert response.status_code == 200
    assert response.get_json()["nodes"] == []


def test_hub_requires_token_for_all_api_categories() -> None:
    client = create_app([HubNode(name="gpu-a", base_url="http://x")]).test_client()

    responses = [
        client.get("/api/summary"),
        client.post("/api/hub/nodes/gpu-a/ack"),
        client.post("/api/hub/command", json={"text": "list"}),
        client.post("/api/hub/ingress/webhook", json={"text": "list"}),
        client.get("/api/hub/events"),
        client.post("/api/hub/events", json={"event_id": "event-1"}),
    ]

    assert [response.status_code for response in responses] == [401] * len(responses)
    assert all(response.get_json() == {"ok": False, "error": "unauthorized"} for response in responses)


def test_hub_main_requires_configured_token(tmp_path: Path, monkeypatch) -> None:
    nodes_path = tmp_path / "nodes.yaml"
    nodes_path.write_text("nodes: []\n", encoding="utf-8")

    monkeypatch.setattr(hub, "load_nodes", lambda path: [])

    with pytest.raises(ValueError, match="hub.auth_token is required"):
        hub.main(["--nodes", str(nodes_path)])


def test_hub_main_runs_with_configured_token(tmp_path: Path, monkeypatch) -> None:
    nodes_path = tmp_path / "nodes.yaml"
    nodes_path.write_text("hub:\n  auth_token: secret\nnodes: []\n", encoding="utf-8")
    calls = []

    monkeypatch.setattr(hub, "load_nodes", lambda path: [])
    monkeypatch.setattr(hub.Flask, "run", lambda self, **kwargs: calls.append(kwargs))

    assert hub.main(["--nodes", str(nodes_path), "--host", "0.0.0.0", "--port", "8099"]) == 0
    assert calls == [{"host": "0.0.0.0", "port": 8099}]


    client = create_app([HubNode(name="a", base_url="http://x")], auth_token="hub-secret").test_client()

    html = client.get("/").get_data(as_text=True)

    assert "Hub summary" in html
    assert "Total Nodes" in html
    assert "OK Nodes" in html
    assert "Alerting Nodes" in html
    assert "Error Nodes" in html
    assert "Node Detail" in html
    assert "data-filter=\"alerting\"" in html
    assert "Hub token" in html
    assert "monitorHubToken" in html
    assert "Authorization" in html
    assert "Recent Events" in html
    assert "Mirrored events are append-only observations" in html
    assert "/api/hub/events?limit=20" in html
    assert "Last Sample" in html
    assert "Collector Errors" in html
    assert "Notifier" in html
    assert "does not execute remote commands or edit remote config" in html
    assert "@media(max-width:820px)" in html


def test_hub_page_uses_dom_safe_rendering() -> None:
    client = create_app([HubNode(name="a", base_url="http://x")], auth_token="hub-secret").test_client()

    html = client.get("/").get_data(as_text=True)

    assert "textContent" in html
    assert "replaceChildren" in html
    assert "innerHTML" not in html


def test_hub_command_supports_list_and_rejects_unknown_target() -> None:
    nodes = [HubNode(name="gpu-a", base_url="http://x", aliases=("10.0.0.1",))]

    listed = execute_hub_command(nodes, "list")
    missing = execute_hub_command(nodes, "gpu-b status")

    assert listed == {"ok": True, "action": "list", "nodes": ["gpu-a"]}
    assert missing["ok"] is False
    assert missing["error"] == "target not found"


def test_hub_command_summary_uses_whitelisted_target(monkeypatch) -> None:
    def fake_collect(nodes):
        return {"ok": True, "nodes": [{"name": nodes[0].name, "ok": True, "monitor_state": "ACTIVE", "gpu_ids": [0], "active_alert": ""}]}

    monkeypatch.setattr("monitor.hub.collect_nodes", fake_collect)
    result = execute_hub_command([HubNode(name="gpu-a", base_url="http://x", aliases=("10.0.0.1",))], "10.0.0.1 summary")

    assert result["ok"] is True
    assert result["target"] == "gpu-a"
    assert result["action"] == "summary"
    assert "gpu-a ACTIVE" in result["message"]


def test_hub_restricted_control_routes_forward_allowed_paths(monkeypatch) -> None:
    calls = []

    def fake_post(node, path, payload):
        calls.append((node.name, path, payload))
        return True, {"ok": True}

    monkeypatch.setattr("monitor.hub.post_json", fake_post)
    client = create_app([HubNode(name="gpu-a", base_url="http://x", token="node-secret")], auth_token="hub-secret").test_client()

    unauthorized = client.post("/api/hub/nodes/gpu-a/ack")
    ack = client.post("/api/hub/nodes/gpu-a/ack", headers={"Authorization": "Bearer hub-secret"})
    silence = client.post("/api/hub/nodes/gpu-a/silence", json={"mode": "1h"}, headers={"Authorization": "Bearer hub-secret"})
    invalid = client.post("/api/hub/nodes/gpu-a/silence", json={"mode": "2h"}, headers={"Authorization": "Bearer hub-secret"})

    assert unauthorized.status_code == 401
    assert ack.status_code == 200
    assert silence.status_code == 200
    assert invalid.status_code == 400
    assert calls == [("gpu-a", "/api/acknowledge-alert", {}), ("gpu-a", "/api/alert-silence", {"mode": "1h"})]
    assert "node-secret" not in ack.get_data(as_text=True)


def test_hub_command_route_rejects_non_whitelisted_action() -> None:
    client = create_app([HubNode(name="gpu-a", base_url="http://x")], auth_token="hub-secret").test_client()

    response = client.post("/api/hub/command", json={"text": "gpu-a reload"}, headers={"Authorization": "Bearer hub-secret"})

    assert response.status_code == 400
    assert response.get_json()["error"] == "action must be one of status, summary, ack, silence"


def test_hub_ingress_webhook_normalizes_and_runs_command() -> None:
    client = create_app([HubNode(name="gpu-a", base_url="http://x")], auth_token="hub-secret").test_client()

    unauthorized = client.post("/api/hub/ingress/webhook", json={"text": "list"})
    response = client.post(
        "/api/hub/ingress/webhook",
        json={"source": "custom-webhook", "sender": "sunny", "message_id": "m1", "text": "list"},
        headers={"Authorization": "Bearer hub-secret"},
    )

    assert unauthorized.status_code == 401
    assert response.status_code == 200
    body = response.get_json()
    assert body["ok"] is True
    assert body["ingress"]["source"] == "custom-webhook"
    assert body["ingress"]["sender"] == "sunny"
    assert body["command"]["nodes"] == ["gpu-a"]
    assert body["reply"] == "hub list ok"


def test_hub_ingress_wecom_accepts_content_field() -> None:
    client = create_app([HubNode(name="gpu-a", base_url="http://x")], auth_token="hub-secret").test_client()

    response = client.post(
        "/api/hub/ingress/wecom",
        json={"FromUserName": "sunny", "content": "help"},
        headers={"Authorization": "Bearer hub-secret"},
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["ingress"]["sender"] == "sunny"
    assert "Commands:" in body["reply"]


def test_hub_ingress_rejects_missing_text() -> None:
    client = create_app([], auth_token="hub-secret").test_client()

    response = client.post(
        "/api/hub/ingress/websocket",
        json={"sender": "sunny"},
        headers={"Authorization": "Bearer hub-secret"},
    )

    assert response.status_code == 400
    assert response.get_json()["error"] == "text is required"


def test_hub_events_require_auth_and_store_recent_events() -> None:
    client = create_app([], auth_token="hub-secret").test_client()
    event = {
        "event_id": "gpu-a:1",
        "event_type": "alert.fired",
        "node_id": "gpu-a",
        "severity": "warning",
        "created_at": "2026-07-04T12:00:00Z",
        "message": "low usage",
    }

    assert client.get("/api/hub/events").status_code == 401
    assert client.post("/api/hub/events", json=event).status_code == 401

    headers = {"Authorization": "Bearer hub-secret"}
    created = client.post("/api/hub/events", json=event, headers=headers)
    duplicate = client.post("/api/hub/events", json=event, headers=headers)
    listed = client.get("/api/hub/events", headers=headers)

    assert created.status_code == 200
    assert created.get_json()["accepted"] == 1
    assert duplicate.status_code == 200
    assert duplicate.get_json()["duplicates"] == 1
    body = listed.get_json()
    assert body["ok"] is True
    assert len(body["events"]) == 1
    assert body["events"][0]["event_id"] == "gpu-a:1"


def test_hub_events_reject_missing_event_id() -> None:
    client = create_app([], auth_token="hub-secret").test_client()

    response = client.post(
        "/api/hub/events",
        json={"event_type": "alert.fired"},
        headers={"Authorization": "Bearer hub-secret"},
    )

    assert response.status_code == 400
    assert response.get_json()["errors"] == ["event_id is required"]


def test_hub_events_redact_sensitive_fields() -> None:
    client = create_app([], auth_token="hub-secret").test_client()
    event = {
        "event_id": "gpu-a:secret",
        "event_type": "alert.notification_succeeded",
        "node_id": "gpu-a",
        "payload": {
            "token": "node-token",
            "authorization": "Bearer abc",
            "webhook_url": "https://example.invalid/hook",
            "safe": "kept",
        },
    }

    headers = {"Authorization": "Bearer hub-secret"}
    response = client.post("/api/hub/events", json=event, headers=headers)
    listed = client.get("/api/hub/events", headers=headers)
    text = listed.get_data(as_text=True)

    assert response.status_code == 200
    assert "node-token" not in text
    assert "Bearer abc" not in text
    assert "https://example.invalid/hook" not in text
    assert listed.get_json()["events"][0]["payload"]["safe"] == "kept"
