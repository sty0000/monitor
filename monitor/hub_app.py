from __future__ import annotations

import hmac
import logging
import uuid
from typing import Any, Callable

from flask import Flask, jsonify, request

from .commands import Command
from .control_service import HubControlService
from .hub_client import post_json as default_post_json
from .hub_command import SILENCE_MODES
from .hub_events import HubEventStore
from .hub_nodes import HubNode, resolve_node
from .hub_page import render_hub_page
from .hub_protocol import ingest_hub_events, ingress_reply, normalize_ingress_message

LOGGER = logging.getLogger("gpu-monitor")
SummaryCollector = Callable[[list[HubNode]], dict[str, Any]]
CommandExecutor = Callable[..., dict[str, Any]]
PostJson = Callable[[HubNode, str, dict[str, Any]], tuple[bool, Any]]


def create_hub_app(
    nodes: list[HubNode],
    *,
    auth_token: str = "",
    collect_nodes: SummaryCollector,
    execute_hub_command: CommandExecutor,
    post_json: PostJson = default_post_json,
) -> Flask:
    app = Flask(__name__)
    event_store = HubEventStore()
    hub_control = HubControlService(
        lambda text, sender, source: execute_hub_command(nodes, text, sender=sender, source=source)
    )

    def _authorized() -> bool:
        expected = f"Bearer {auth_token.strip()}"
        header = request.headers.get("Authorization", "")
        return bool(auth_token.strip()) and hmac.compare_digest(header, expected)

    def _summarize_node(node: HubNode) -> dict[str, Any]:
        return collect_nodes([node])["nodes"][0]

    @app.get("/")
    def index() -> str:
        return render_hub_page()

    @app.get("/api/summary")
    @app.get("/api/hub/summary")
    def summary() -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        return jsonify(collect_nodes(nodes))

    @app.get("/api/hub/nodes/<path:name>/summary")
    def node_summary(name: str) -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        node = resolve_node(nodes, name)
        if node is None:
            return jsonify({"ok": False, "error": "target not found", "target": name}), 404
        return jsonify({"ok": True, "node": _summarize_node(node)})

    @app.post("/api/hub/nodes/<path:name>/ack")
    def node_ack(name: str) -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        node = resolve_node(nodes, name)
        if node is None:
            return jsonify({"ok": False, "error": "target not found", "target": name}), 404
        request_id = str(request.headers.get("X-Request-ID") or uuid.uuid4())
        ok, data = post_json(node, "/api/acknowledge-alert", {})
        LOGGER.info("hub ack forwarded", extra={"event_type": "hub_command", "request_id": request_id, "target": name, "action": "ack", "ok": ok})
        return jsonify({"ok": ok, "request_id": request_id, "target": node.name, "action": "ack", "result": data}), 200 if ok else 502

    @app.post("/api/hub/nodes/<path:name>/silence")
    def node_silence(name: str) -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        node = resolve_node(nodes, name)
        if node is None:
            return jsonify({"ok": False, "error": "target not found", "target": name}), 404
        payload = request.get_json(silent=True) or {}
        mode = str(payload.get("mode") or "1h").lower()
        if mode not in SILENCE_MODES:
            return jsonify({"ok": False, "error": "mode must be one of 1h, today, permanent, clear"}), 400
        request_id = str(request.headers.get("X-Request-ID") or uuid.uuid4())
        ok, data = post_json(node, "/api/alert-silence", {"mode": mode})
        LOGGER.info("hub silence forwarded", extra={"event_type": "hub_command", "request_id": request_id, "target": name, "action": "silence", "mode": mode, "ok": ok})
        return jsonify({"ok": ok, "request_id": request_id, "target": node.name, "action": "silence", "mode": mode, "result": data}), 200 if ok else 502

    @app.post("/api/hub/command")
    def hub_command() -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        payload = request.get_json(silent=True) or {}
        text = str(payload.get("text") or "")
        request_id = str(payload.get("request_id") or uuid.uuid4())
        command = Command(
            name="hub.text_command",
            payload={"text": text},
            request_id=request_id,
            source=str(payload.get("source") or "hub"),
            actor=str(payload.get("sender") or "anonymous"),
        )
        outcome = hub_control.execute(command)
        result = {**outcome.to_dict(), **outcome.data, "request_id": request_id}
        if not outcome.ok:
            result["error"] = outcome.message
        return jsonify(result), 200 if outcome.ok else 400

    @app.post("/api/hub/ingress/<kind>")
    def hub_ingress(kind: str) -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        normalized = normalize_ingress_message(kind, request.get_json(silent=True))
        if not normalized.get("ok"):
            return jsonify(normalized), 400
        request_id = str(normalized.get("message_id") or uuid.uuid4())
        command = Command(
            name="hub.text_command",
            payload={"text": str(normalized["text"])},
            request_id=request_id,
            source=str(normalized.get("source") or kind),
            actor=str(normalized.get("sender") or ""),
        )
        outcome = hub_control.execute(command)
        result = {**outcome.to_dict(), **outcome.data, "request_id": request_id}
        response = {
            "ok": outcome.ok,
            "request_id": request_id,
            "ingress": normalized,
            "command": result,
            "reply": ingress_reply(result),
        }
        LOGGER.info("hub ingress handled", extra={"event_type": "hub_ingress", "request_id": request_id, "kind": kind, "source": normalized.get("source"), "sender": normalized.get("sender"), "ok": outcome.ok})
        return jsonify(response), 200 if outcome.ok else 400

    @app.post("/api/hub/ingress/webhook")
    def hub_ingress_webhook() -> Any:
        return hub_ingress("webhook")

    @app.post("/api/hub/ingress/wecom")
    def hub_ingress_wecom() -> Any:
        return hub_ingress("wecom")

    @app.post("/api/hub/ingress/websocket")
    def hub_ingress_websocket() -> Any:
        return hub_ingress("websocket")

    @app.get("/api/hub/events")
    def hub_events() -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        try:
            limit = int(request.args.get("limit", "100"))
        except ValueError:
            limit = 100
        return jsonify({"ok": True, "events": event_store.list(limit=limit)})

    @app.post("/api/hub/events")
    def hub_events_ingest() -> Any:
        if not _authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        payload = request.get_json(silent=True)
        result = ingest_hub_events(event_store, payload)
        status = 200 if result.get("ok") or result.get("duplicates") else 400
        LOGGER.info("hub events ingested", extra={"event_type": "hub_events_ingest", "accepted": result.get("accepted"), "duplicates": result.get("duplicates"), "ok": result.get("ok")})
        return jsonify(result), status

    return app
