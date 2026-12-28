from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .node_protocol import PROTOCOL_VERSION

REQUIRED_FIELDS = {"ok"}


@dataclass(frozen=True)
class ProtocolError:
    code: str
    message: str


def validate_node_payload(payload: Any, *, expected_version: int = PROTOCOL_VERSION) -> ProtocolError | None:
    if not isinstance(payload, dict):
        return ProtocolError("INVALID_RESPONSE", "node response must be an object")
    version = payload.get("protocol_version", expected_version)
    if type(version) is not int or version != expected_version:
        return ProtocolError("PROTOCOL_MISMATCH", f"expected protocol version {expected_version}")
    if not REQUIRED_FIELDS.issubset(payload):
        return ProtocolError("INVALID_RESPONSE", "node response is missing required fields")
    if not isinstance(payload.get("ok"), bool):
        return ProtocolError("INVALID_RESPONSE", "node response ok must be boolean")
    return None
