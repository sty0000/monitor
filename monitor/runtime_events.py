from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger("gpu-monitor")

SENSITIVE_EVENT_KEYS = {"token", "authorization", "password", "secret", "webhook", "webhook_url"}


def _redact(value: Any, key: str = "") -> Any:
    if key.lower() in SENSITIVE_EVENT_KEYS:
        return "***"
    if isinstance(value, dict):
        return {str(item_key): _redact(item_value, str(item_key)) for item_key, item_value in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def build_runtime_event(kind: str, message: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "kind": kind,
        "message": message,
    }
    if extra:
        payload["extra"] = _redact(extra)
    return payload


def append_runtime_event(events: deque[dict[str, Any]], lock: threading.Lock, payload: dict[str, Any]) -> None:
    with lock:
        events.appendleft(payload)


def persist_runtime_event(path: Path, payload: dict[str, Any], enabled: bool) -> str:
    if not enabled:
        return ""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return ""
    except OSError as exc:
        LOGGER.exception("Failed to persist runtime event", extra={"event_type": "event_persist_error"})
        return str(exc)
