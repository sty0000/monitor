from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class RuntimeSnapshot:
    value: dict[str, Any]


class SnapshotStore:
    def __init__(self, snapshot_provider: Callable[[], dict[str, Any]]) -> None:
        self._snapshot_provider = snapshot_provider

    def read(self) -> RuntimeSnapshot:
        # Copy at the seam so callers cannot mutate Runtime-owned state.
        return RuntimeSnapshot(deepcopy(self._snapshot_provider()))
