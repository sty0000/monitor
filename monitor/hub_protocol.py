from __future__ import annotations

from typing import Any, Protocol

ALLOWED_COMMAND_ACTIONS = {"status", "summary", "ack", "silence"}
SENSITIVE_EVENT_KEYS = {"token", "authorization", "password", "secret", "webhook_url", "url"}


class HubEventStoreProtocol(Protocol):
    def add(self, raw: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        ...


def _parse_command_text(text: str) -> dict[str, Any]:
    parts = text.split()
    if not parts:
        return {"ok": False, "error": "command is required"}
    if len(parts) == 1 and parts[0].lower() in {"help", "list"}:
        return {"ok": True, "action": parts[0].lower(), "target": "", "args": []}
    if len(parts) < 2:
        return {"ok": False, "error": "command must be '<target> <action> [args]'"}
    target = parts[0]
    action = parts[1].lower()
    if action not in ALLOWED_COMMAND_ACTIONS:
        return {"ok": False, "error": "action must be one of status, summary, ack, silence"}
    return {"ok": True, "target": target, "action": action, "args": parts[2:]}


def _redact_event_value(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_EVENT_KEYS:
                redacted[str(key)] = "***"
            else:
                redacted[str(key)] = _redact_event_value(item)
        return redacted
    if isinstance(value, list):
        return [_redact_event_value(item) for item in value]
    return value


def normalize_hub_event(raw: dict[str, Any]) -> dict[str, Any]:
    event_id = str(raw.get("event_id") or "").strip()
    if not event_id:
        raise ValueError("event_id is required")
    event_type = str(raw.get("event_type") or "").strip()
    if not event_type:
        raise ValueError("event_type is required")
    event = _redact_event_value(raw)
    event["event_id"] = event_id
    event["event_type"] = event_type
    event.setdefault("schema_version", 1)
    return event


def ingest_hub_events(store: HubEventStoreProtocol, payload: Any) -> dict[str, Any]:
    raw_events = payload.get("events") if isinstance(payload, dict) and isinstance(payload.get("events"), list) else [payload]
    accepted = 0
    duplicates = 0
    errors: list[str] = []
    for raw in raw_events:
        if not isinstance(raw, dict):
            errors.append("event must be an object")
            continue
        try:
            added, _ = store.add(raw)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if added:
            accepted += 1
        else:
            duplicates += 1
    return {"ok": not errors, "accepted": accepted, "duplicates": duplicates, "errors": errors}


def normalize_ingress_message(kind: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {"ok": False, "error": "payload must be an object"}
    text = payload.get("text") or payload.get("content") or payload.get("message") or ""
    if isinstance(text, dict):
        text = text.get("content") or text.get("text") or ""
    if not str(text).strip():
        return {"ok": False, "error": "text is required"}
    sender = payload.get("sender") or payload.get("user") or payload.get("user_id") or payload.get("FromUserName") or ""
    group = payload.get("group") or payload.get("chat_id") or payload.get("ChatId") or ""
    message_id = payload.get("message_id") or payload.get("msg_id") or payload.get("MsgId") or ""
    return {
        "ok": True,
        "kind": kind,
        "source": str(payload.get("source") or kind),
        "sender": str(sender),
        "group": str(group),
        "message_id": str(message_id),
        "text": str(text).strip(),
    }


def ingress_reply(result: dict[str, Any]) -> str:
    if result.get("message"):
        return str(result["message"])
    if result.get("ok"):
        action = result.get("action") or "command"
        target = result.get("target") or "hub"
        return f"{target} {action} ok"
    return "ERROR: " + str(result.get("error") or "command failed")
