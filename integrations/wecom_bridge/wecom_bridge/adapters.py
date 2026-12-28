from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol


@dataclass(frozen=True)
class NormalizedMessage:
    source: str
    sender: str
    group: str
    message_id: str
    text: str
    raw: dict[str, Any]


class BridgeAdapter(Protocol):
    def verify_url(self, args: Mapping[str, str]) -> str:
        ...

    def parse_message(self, args: Mapping[str, str], body: bytes) -> NormalizedMessage:
        ...

    def render_reply(self, message: NormalizedMessage, reply: str) -> str | bytes:
        ...
