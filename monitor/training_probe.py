from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Protocol


@dataclass(frozen=True)
class TrainingStatus:
    status: str
    active: bool
    job_id: str | None = None
    job_name: str | None = None
    progress: float | None = None
    last_progress_at: str | None = None
    heartbeat_age_seconds: float | None = None
    source: str = "unknown"
    details: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class TrainingProbeRequest:
    process_ids: tuple[int, ...] = ()
    heartbeat_path: str | None = None
    checkpoint_path: str | None = None
    completion_path: str | None = None
    stalled_after_seconds: float | None = None


class TrainingProbe(Protocol):
    def inspect(self, request: TrainingProbeRequest) -> TrainingStatus: ...
