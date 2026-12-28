from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .training_probe import TrainingProbeRequest, TrainingStatus


class ProcessTrainingProbe:
    def inspect(self, request: TrainingProbeRequest) -> TrainingStatus:
        if not request.process_ids:
            return TrainingStatus(status="NO_JOB", active=False, source="process")
        return TrainingStatus(
            status="RUNNING",
            active=True,
            source="process",
            details={"process_count": len(request.process_ids), "process_ids": tuple(request.process_ids)},
        )


class FilesystemTrainingProbe:
    def inspect(self, request: TrainingProbeRequest) -> TrainingStatus:
        paths = [path for path in (request.heartbeat_path, request.checkpoint_path) if path]
        if request.completion_path:
            paths.append(request.completion_path)
        # A new run can write progress after an earlier completion marker.
        # Read each mtime once so marker rotation cannot break a GPU sample.
        existing: dict[str, float] = {}
        for path in paths:
            try:
                existing[path] = Path(path).stat().st_mtime
            except FileNotFoundError:
                continue
            except OSError:
                return TrainingStatus(status="UNKNOWN", active=False, source="filesystem", details={"unreadable_path": path})
        if not existing:
            return TrainingStatus(status="UNKNOWN", active=False, source="filesystem", details={"checked_paths": paths})
        latest, mtime = max(existing.items(), key=lambda item: (item[1], item[0] == request.completion_path))
        if latest == request.completion_path:
            return TrainingStatus(status="COMPLETED", active=False, source="filesystem", details={"completion_path": latest})
        timestamp = datetime.fromtimestamp(mtime, timezone.utc).isoformat()
        age_seconds = max(0.0, datetime.now(timezone.utc).timestamp() - mtime)
        status = "SUSPECTED_STALLED" if request.stalled_after_seconds is not None and age_seconds >= request.stalled_after_seconds else "RUNNING"
        return TrainingStatus(
            status=status, active=status == "RUNNING", last_progress_at=timestamp,
            heartbeat_age_seconds=age_seconds, source="filesystem", details={"latest_path": latest},
        )
