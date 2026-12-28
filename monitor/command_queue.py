from __future__ import annotations

from dataclasses import dataclass
from queue import Queue
from typing import Any

from .commands import Command, CommandResult
from .runtime_writer import RuntimeWriter


@dataclass
class CommandQueue:
    writer: RuntimeWriter

    def __post_init__(self) -> None:
        self._queue: Queue[Command] = Queue()

    def submit(self, command: Command, timeout: float | None = None) -> CommandResult:
        # Compatibility queue seam: execution remains synchronous through the
        # existing single writer until the full RuntimeEngine extraction.
        self._queue.put(command)
        queued = self._queue.get()
        return self.writer.submit(queued, timeout=timeout)
