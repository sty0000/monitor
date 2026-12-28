from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .config import HubMirrorConfig

SENSITIVE_KEYS = {"token", "authorization", "password", "secret", "webhook_url", "url", "headers"}


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            text_key = str(key)
            if text_key.lower() in SENSITIVE_KEYS:
                result[text_key] = "***"
            else:
                result[text_key] = _redact(item)
        return result
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


class HubMirrorClient:
    def __init__(self, config: HubMirrorConfig, instance_name: str) -> None:
        self.config = config
        self.instance_name = instance_name
        self.sequence = 0

    def send_event(self, event_type: str, payload: dict[str, Any]) -> bool:
        if not self.config.enabled or not self.config.url:
            return False
        self.sequence += 1
        event = {
            "event_id": f"{self.instance_name}:{self.sequence}",
            "schema_version": 1,
            "node_id": self.instance_name,
            "node_name": self.instance_name,
            "event_type": event_type,
            "severity": str(payload.get("severity") or "info"),
            "created_at": str(payload.get("ts") or payload.get("timestamp") or ""),
            "message": str(payload.get("message") or ""),
            "payload": _redact(payload),
        }
        data = json.dumps(event, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.config.url, data=data, method="POST")
        request.add_header("Accept", "application/json")
        request.add_header("Content-Type", "application/json")
        if self.config.token:
            request.add_header("Authorization", f"Bearer {self.config.token}")
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                return 200 <= response.status < 300
        except (urllib.error.URLError, TimeoutError, OSError):
            return False


def build_hub_mirror_client(config: HubMirrorConfig, instance_name: str) -> HubMirrorClient:
    return HubMirrorClient(config, instance_name)
