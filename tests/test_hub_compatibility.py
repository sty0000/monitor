from __future__ import annotations

import io
import json
from email.message import Message
from pathlib import Path
import urllib.error
import urllib.request
import urllib.response

import pytest

from monitor.hub_client import MAX_NODE_RESPONSE_BYTES, fetch_json, post_json
from monitor.hub_nodes import HubNode, load_nodes
from monitor.hub_summary import collect_nodes
from monitor.node_client import HttpNodeClient
from monitor.node_protocol import node_status_to_json


NODE = HubNode("legacy", "http://node.invalid", token="mock-sensitive")


@pytest.mark.parametrize("versioned", [False, True])
def test_summary_accepts_legacy_and_versioned_status(monkeypatch, versioned):
    sample = {"gpu_count": 1, "gpu_ids": [0]}
    status = {"version": "0.2.0", "sample": sample}
    if versioned:
        status.update(ok=True, protocol_version=1)
    payloads = {"/api/health": {"ok": True, "monitor_state": "ACTIVE"}, "/api/status": status}
    monkeypatch.setattr("monitor.node_client.fetch_json", lambda node, path: (True, payloads[path]))
    summary = collect_nodes([NODE])
    assert summary["ok"]
    assert summary["nodes"][0]["gpu_count"] == 1
    assert "mock-sensitive" not in json.dumps(summary)


@pytest.mark.parametrize(("endpoint", "ok", "reply", "code"), [
    ("health", True, {"sample": {}}, "INVALID_RESPONSE"),
    ("health", True, {"ok": False, "error": "mock-sensitive"}, "NODE_ERROR"),
    ("status", True, {"protocol_version": 1, "sample": {}}, "INVALID_RESPONSE"),
    ("status", True, {"sample": None}, "INVALID_RESPONSE"),
    ("status", True, {"ok": True, "sample": []}, "INVALID_RESPONSE"),
    ("status", True, {"ok": False, "sample": {}, "error": "mock-sensitive"}, "NODE_ERROR"),
    ("status", True, {"sample": {}, "error": "mock-sensitive"}, "INVALID_RESPONSE"),
    ("status", True, {"protocol_version": True, "ok": True, "sample": {}}, "PROTOCOL_MISMATCH"),
    ("status", False, {"error": "HTTP 401 unauthorized: mock-sensitive"}, "AUTH_FAILED"),
    ("health", False, {"error": "timeout: mock-sensitive"}, "TIMEOUT"),
    ("health", False, {"error": "mock-sensitive"}, "UNREACHABLE"),
])
def test_bad_reply_isolated_to_one_endpoint_and_node(monkeypatch, endpoint, ok, reply, code):
    def fake_get(node, path):
        if node == NODE and path.endswith(endpoint):
            return ok, reply
        return True, {"ok": True} if path.endswith("health") else {"sample": {"gpu_count": 4}}

    monkeypatch.setattr("monitor.node_client.fetch_json", fake_get)
    result = HttpNodeClient().status(NODE)
    assert result.reachable and result.error.code == code
    assert getattr(result, endpoint) is None
    assert result.health or result.status
    assert "mock-sensitive" not in node_status_to_json(result)
    summary = collect_nodes([NODE, HubNode("good", "http://next.invalid")])
    assert not summary["ok"]
    assert summary["nodes"][0]["error_code"] == code
    assert summary["nodes"][1]["ok"] and summary["nodes"][1]["gpu_count"] == 4


def test_legacy_list_and_malformed_node_configuration(tmp_path: Path):
    path = tmp_path / "nodes.yaml"
    path.write_text("- name: legacy\n  url: http://node.invalid\n  token: mock-sensitive\n", encoding="utf-8")
    assert load_nodes(path) == [NODE]
    assert "mock-sensitive" not in repr(NODE)
    for url in ("http://user:mock-sensitive@node", "https://node?key=mock-sensitive", "http://node:99999"):
        path.write_text(f"- base_url: '{url}'\n", encoding="utf-8")
        with pytest.raises(ValueError, match="invalid node URL") as exc:
            load_nodes(path)
        assert "mock-sensitive" not in str(exc.value)


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_authenticated_http_cannot_follow_redirect_or_echo_failure_body(monkeypatch, method):
    calls = []

    def fake_http_open(self, request):
        calls.append((request.full_url, request.get_method(), request.get_header("Authorization")))
        headers = Message()
        headers["Location"] = "http://redirect.invalid/"
        response = urllib.response.addinfourl(io.BytesIO(b"mock-sensitive"), headers, request.full_url, code=302)
        response.msg = "Found"
        return response

    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    monkeypatch.setattr(urllib.request.HTTPHandler, "http_open", fake_http_open)
    ok, result = fetch_json(NODE, "/api/status") if method == "GET" else post_json(NODE, "/api/status", {})
    assert calls == [(NODE.base_url + "/api/status", method, "Bearer mock-sensitive")]
    assert not ok and result["error"] == "HTTP 302"


@pytest.mark.parametrize("body", [
    b"not JSON", b"", b'{"value":NaN}', b'{"value":1e500}',
    pytest.param(b'"' + b'x' * MAX_NODE_RESPONSE_BYTES + b'"', id="above-body-limit"),
])
def test_bad_http_body_classified_and_bounded(monkeypatch, body):
    response = io.BytesIO(body)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", lambda *args, **kwargs: response)
    ok, result = fetch_json(NODE, "/api/status")
    assert not ok and result["code"] == "INVALID_RESPONSE"
    assert response.closed


def test_wrapped_timeout_does_not_leak_transport_detail(monkeypatch):
    def fake_open(*args, **kwargs):
        raise urllib.error.URLError(TimeoutError("mock-sensitive"))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fake_open)
    result = HttpNodeClient().status(NODE)
    assert result.error.code == "TIMEOUT"
    assert "mock-sensitive" not in node_status_to_json(result)
