from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .commands import Command, CommandResult
from .runtime_service import MonitorRuntimeService


@dataclass
class RuntimeWriter:
    runtime: MonitorRuntimeService

    def submit(self, command: Command, timeout: float | None = None) -> CommandResult:
        # The compatibility service remains the single writer; this seam makes
        # the invariant explicit without creating a second worker loop.
        if command.name == "config.reload":
            result = self.runtime.reload_config()
            return CommandResult(bool(result.get("ok", True)), "OK", "config reloaded", command.request_id, result)
        return CommandResult(False, "UNKNOWN_COMMAND", f"writer does not handle {command.name}", command.request_id)
