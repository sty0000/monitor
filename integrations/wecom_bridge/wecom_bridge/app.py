from __future__ import annotations

import argparse
from pathlib import Path
from typing import Mapping
import uuid

from flask import Flask, Response, request

from .adapters import BridgeAdapter, NormalizedMessage
from .client import HubClient
from .control import HubCommandGateway
from .config import BridgeConfig, load_config
from .crypto import WeComAdapter, WeComCryptoError


def create_app(config: BridgeConfig, adapter: BridgeAdapter | None = None, hub_client: HubClient | None = None) -> Flask:
    app = Flask(__name__)
    active_adapter = adapter or WeComAdapter(
        corp_id=config.wecom.corp_id,
        token=config.wecom.token,
        encoding_aes_key=config.wecom.encoding_aes_key,
    )
    active_hub = hub_client or HubClient(config.hub)
    command_gateway = HubCommandGateway(active_hub)

    def _args() -> Mapping[str, str]:
        return {key: value for key, value in request.args.items()}

    def _is_allowed(message: NormalizedMessage) -> bool:
        sender = message.sender.strip()
        return bool(sender) and (config.security.allow_all_users or sender in config.security.allowed_users)

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/wecom/callback")
    def verify_url() -> Response:
        try:
            plain = active_adapter.verify_url(_args())
        except WeComCryptoError as exc:
            return Response(str(exc), status=400)
        return Response(plain, mimetype="text/plain")

    @app.post("/wecom/callback")
    def callback() -> Response:
        body = request.get_data(cache=False)
        if len(body) > config.security.max_body_bytes:
            return Response("request body too large", status=413)
        try:
            message = active_adapter.parse_message(_args(), body)
        except Exception as exc:  # noqa: BLE001
            return Response(str(exc), status=400)
        if not _is_allowed(message):
            reply = "ERROR: unauthorized sender"
        elif not message.text:
            reply = "Only text commands are supported."
        else:
            request_id = str(message.message_id or uuid.uuid4())
            try:
                outcome = command_gateway.execute(message, request_id)
                reply = outcome.reply
            except TypeError:
                reply = active_hub.send(message)

            reply = f"[{request_id}] {reply}"
        try:
            rendered = active_adapter.render_reply(message, reply)
        except Exception as exc:  # noqa: BLE001
            return Response(str(exc), status=500)
        return Response(rendered, mimetype="application/xml")

    return app


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run optional WeCom self-built app callback bridge for monitor Hub")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"), help="Bridge YAML config path")
    parser.add_argument("--host", default="127.0.0.1", help="Bridge listen host")
    parser.add_argument("--port", type=int, default=8100, help="Bridge listen port")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    app = create_app(load_config(args.config))
    app.run(host=args.host, port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
