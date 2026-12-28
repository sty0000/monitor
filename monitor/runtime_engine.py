from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .commands import Command, CommandResult
from .runtime_writer import RuntimeWriter


@dataclass
class RuntimeEngine:
    writer: RuntimeWriter
    started: bool = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def submit(self, command: Command, timeout: float | None = None) -> CommandResult:
        if not self.started:
            self.start()
        return self.writer.submit(command, timeout=timeout)
