from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BridgeCommand:
    text: str
    request_id: str
    source: str
    actor: str


@dataclass(frozen=True)
class BridgeCommandResult:
    ok: bool
    reply: str
    request_id: str
    data: dict[str, Any]


class HubCommandGateway:
    """Maps the Bridge transport to Hub's restricted command ingress."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def execute(self, message: Any, request_id: str) -> BridgeCommandResult:
        reply = self.client.send(message, request_id=request_id)
        return BridgeCommandResult(
            ok=not reply.startswith("ERROR:"),
            reply=reply,
            request_id=request_id,
            data={"source": message.source, "sender": message.sender},
        )
