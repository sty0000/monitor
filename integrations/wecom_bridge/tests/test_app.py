from __future__ import annotations

from wecom_bridge.adapters import NormalizedMessage
from wecom_bridge.app import create_app
from wecom_bridge.config import BridgeConfig, HubConfig, SecurityConfig, WeComConfig


class FakeAdapter:
    def verify_url(self, args):
        if args.get("ok") != "1":
            raise ValueError("bad signature")
        return "verified"

    def parse_message(self, args, body):
        text = body.decode("utf-8")
        return NormalizedMessage(source="wecom-app", sender=args.get("sender", "sunny"), group="", message_id="m1", text=text, raw={})

    def render_reply(self, message, reply):
        return f"reply:{message.sender}:{reply}"


class FakeHub:
    def __init__(self) -> None:
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        return f"hub:{message.text}"


def _config(allowed_users=None, *, allow_all_users: bool = False) -> BridgeConfig:
    return BridgeConfig(
        wecom=WeComConfig(corp_id="ww", token="token", encoding_aes_key="A" * 43),
        hub=HubConfig(url="http://hub/api/hub/ingress/wecom", token="hub-token"),
        security=SecurityConfig(
            allowed_users=allowed_users or [],
            allow_all_users=allow_all_users,
            max_body_bytes=32,
        ),
    )


def test_verify_url_uses_adapter() -> None:
    client = create_app(_config(), adapter=FakeAdapter(), hub_client=FakeHub()).test_client()

    response = client.get("/wecom/callback?ok=1")

    assert response.status_code == 200
    assert response.get_data(as_text=True) == "verified"


def test_callback_forwards_text_to_hub_and_renders_reply() -> None:
    hub = FakeHub()
    client = create_app(_config(allowed_users=["sunny"]), adapter=FakeAdapter(), hub_client=hub).test_client()

    response = client.post("/wecom/callback?sender=sunny", data=b"gpu-a status")

    assert response.status_code == 200
    assert response.get_data(as_text=True) == "reply:sunny:[m1] hub:gpu-a status"
    assert hub.messages[0].text == "gpu-a status"


def test_callback_rejects_default_empty_allowlist() -> None:
    hub = FakeHub()
    client = create_app(_config(), adapter=FakeAdapter(), hub_client=hub).test_client()

    response = client.post("/wecom/callback?sender=sunny", data=b"gpu-a status")

    assert response.status_code == 200
    assert "unauthorized sender" in response.get_data(as_text=True)
    assert hub.messages == []


def test_callback_allows_explicit_all_users_opt_in() -> None:
    hub = FakeHub()
    client = create_app(_config(allow_all_users=True), adapter=FakeAdapter(), hub_client=hub).test_client()

    response = client.post("/wecom/callback?sender=sunny", data=b"gpu-a status")

    assert response.status_code == 200
    assert response.get_data(as_text=True) == "reply:sunny:[m1] hub:gpu-a status"
    assert hub.messages[0].text == "gpu-a status"


def test_callback_all_users_still_requires_sender_identity() -> None:
    hub = FakeHub()
    client = create_app(_config(allow_all_users=True), adapter=FakeAdapter(), hub_client=hub).test_client()

    response = client.post("/wecom/callback?sender=%20%20", data=b"gpu-a status")

    assert response.status_code == 200
    assert "unauthorized sender" in response.get_data(as_text=True)
    assert hub.messages == []


    hub = FakeHub()
    client = create_app(_config(allowed_users=["alice"]), adapter=FakeAdapter(), hub_client=hub).test_client()

    response = client.post("/wecom/callback?sender=sunny", data=b"gpu-a status")

    assert response.status_code == 200
    assert "unauthorized sender" in response.get_data(as_text=True)
    assert hub.messages == []


def test_callback_rejects_large_body() -> None:
    client = create_app(_config(), adapter=FakeAdapter(), hub_client=FakeHub()).test_client()

    response = client.post("/wecom/callback", data=b"x" * 40)

    assert response.status_code == 413
