import os
from pathlib import Path

from monitor.training_probe import TrainingProbeRequest, TrainingStatus
from monitor.training_probes import FilesystemTrainingProbe, ProcessTrainingProbe


def test_filesystem_probe_detects_completion_and_stall(tmp_path: Path) -> None:
    complete = tmp_path / "complete"
    complete.write_text("done", encoding="utf-8")
    assert FilesystemTrainingProbe().inspect(TrainingProbeRequest(completion_path=str(complete))).status == "COMPLETED"

    heartbeat = tmp_path / "stale"
    heartbeat.write_text("old", encoding="utf-8")
    result = FilesystemTrainingProbe().inspect(TrainingProbeRequest(heartbeat_path=str(heartbeat), stalled_after_seconds=0))
    assert result.status == "SUSPECTED_STALLED"
    assert result.active is False


def test_process_probe_detects_running() -> None:
    result = ProcessTrainingProbe().inspect(TrainingProbeRequest(process_ids=(1, 2)))
    assert result.status == "RUNNING"
    assert result.details["process_count"] == 2


def test_filesystem_probe_uses_heartbeat(tmp_path: Path) -> None:
    heartbeat = tmp_path / "heartbeat"
    heartbeat.write_text("ok", encoding="utf-8")
    result = FilesystemTrainingProbe().inspect(TrainingProbeRequest(heartbeat_path=str(heartbeat)))
    assert result.status == "RUNNING"
    assert result.details["latest_path"] == str(heartbeat)


def test_newer_progress_overrides_previous_completion(tmp_path: Path) -> None:
    complete, progress = tmp_path / "done", tmp_path / "progress"
    complete.touch()
    os.utime(complete, (1000, 1000))
    progress.touch()
    result = FilesystemTrainingProbe().inspect(TrainingProbeRequest(
        completion_path=str(complete), heartbeat_path=str(progress),
    ))
    assert result.status == "RUNNING"


def test_unreadable_file_degrades_to_unknown(monkeypatch) -> None:
    def deny(path):
        raise PermissionError("permission denied")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", deny)
        result = FilesystemTrainingProbe().inspect(TrainingProbeRequest(heartbeat_path="private"))
    assert result.status == "UNKNOWN"


def test_training_status_defaults() -> None:
    status = TrainingStatus(status="NO_JOB", active=False)
    assert status.details == {}
    assert status.source == "unknown"


def test_training_probe_request_is_immutable() -> None:
    request = TrainingProbeRequest(process_ids=(1, 2), heartbeat_path="heartbeat")
    assert request.process_ids == (1, 2)
    assert request.heartbeat_path == "heartbeat"
