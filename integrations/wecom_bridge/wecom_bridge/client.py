from __future__ import annotations

import json
import urllib.error
import urllib.request

from .adapters import NormalizedMessage
from .config import HubConfig


class HubClient:
    def __init__(self, config: HubConfig) -> None:
        self.config = config

    def send(self, message: NormalizedMessage, request_id: str | None = None) -> str:
        payload = {
            "source": message.source,
            "sender": message.sender,
            "group": message.group,
            "message_id": message.message_id,
            "text": message.text,
        }
        if request_id:
            payload["request_id"] = request_id
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.config.url, data=data, method="POST")
        request.add_header("Accept", "application/json")
        request.add_header("Content-Type", "application/json")
        if self.config.token:
            request.add_header("Authorization", f"Bearer {self.config.token}")
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            return f"ERROR: hub returned HTTP {exc.code}: {body[:120]}"
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: hub unavailable: {exc}"
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            return "ERROR: hub returned invalid JSON"
        return str(parsed.get("reply") or parsed.get("error") or "ERROR: hub returned no reply")
