from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Snapshot:
    value: dict[str, Any]


@dataclass
class SnapshotStore:
    provider: Callable[[], dict[str, Any]]

    def read(self) -> Snapshot:
        return Snapshot(deepcopy(self.provider()))
