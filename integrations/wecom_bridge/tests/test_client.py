from __future__ import annotations

import json
import urllib.error

from wecom_bridge.adapters import NormalizedMessage
from wecom_bridge.client import HubClient
from wecom_bridge.control import HubCommandGateway
from wecom_bridge.config import HubConfig


class FakeResponse:
    status = 200

    def __init__(self, body: str) -> None:
        self.body = body.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


def test_hub_client_posts_authorized_payload(monkeypatch) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["timeout"] = timeout
        captured["auth"] = request.get_header("Authorization")
        captured["data"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse('{"reply":"ok"}')

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = HubClient(HubConfig(url="http://hub/api/hub/ingress/wecom", token="hub-token", timeout_seconds=1.5))
    message = NormalizedMessage(source="wecom-app", sender="sunny", group="", message_id="m1", text="list", raw={})

    reply = client.send(message)

    assert reply == "ok"
    assert captured["timeout"] == 1.5
    assert captured["auth"] == "Bearer hub-token"
    assert captured["data"]["text"] == "list"


def test_bridge_command_gateway_preserves_request_id() -> None:
    calls = []

    class FakeClient:
        def send(self, message, request_id=None):
            calls.append((message.text, request_id))
            return "hub list ok"

    message = NormalizedMessage(source="wecom-app", sender="sunny", group="", message_id="m1", text="list", raw={})
    result = HubCommandGateway(FakeClient()).execute(message, "request-1")

    assert result.ok is True
    assert result.request_id == "request-1"
    assert calls == [("list", "request-1")]

def test_hub_client_returns_error_on_http_error(monkeypatch) -> None:
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "unauthorized", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = HubClient(HubConfig(url="http://hub/api/hub/ingress/wecom"))
    message = NormalizedMessage(source="wecom-app", sender="sunny", group="", message_id="m1", text="list", raw={})

    reply = client.send(message)

    assert reply.startswith("ERROR: hub returned HTTP 401")


