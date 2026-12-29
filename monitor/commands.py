from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol


class CommandCode(str, Enum):
    OK = "OK"
    UNKNOWN_COMMAND = "UNKNOWN_COMMAND"
    INVALID_COMMAND = "INVALID_COMMAND"
    COMMAND_REJECTED = "COMMAND_REJECTED"
    COMMAND_FAILED = "COMMAND_FAILED"
    UNAUTHORIZED = "UNAUTHORIZED"
    NODE_UNREACHABLE = "NODE_UNREACHABLE"
    TIMEOUT = "TIMEOUT"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"

    def __str__(self) -> str:
        return self.value


COMMAND_TIMEOUT_MESSAGES = {
    CommandCode.TIMEOUT: "command expired before execution and was cancelled",
    CommandCode.OUTCOME_UNKNOWN: "command outcome unknown. Check status before retrying.",
}


@dataclass(frozen=True)
class Command:
    name: str
    payload: Mapping[str, object] = field(default_factory=dict)
    request_id: str = ""
    source: str = "system"
    actor: str = "system"
    target_node: str | None = None


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    code: str
    message: str
    request_id: str
    data: Mapping[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class ControlService(Protocol):
    def execute(self, command: Command) -> CommandResult: ...


class QueryService(Protocol):
    def status(self, node: str | None = None) -> Mapping[str, Any]: ...
    def health(self, node: str | None = None) -> Mapping[str, Any]: ...
    def history(self, query: Mapping[str, object] | None = None) -> Mapping[str, Any]: ...
    def events(self, query: Mapping[str, object] | None = None) -> Mapping[str, Any]: ...
