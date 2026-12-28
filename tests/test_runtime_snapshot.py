from pathlib import Path

from monitor.snapshot_store import SnapshotStore
from monitor.runtime_service import MonitorRuntimeService


def test_monitor_runtime_snapshot_store_uses_get_snapshot(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")
    runtime = MonitorRuntimeService(config)
    snapshot = SnapshotStore(runtime.get_snapshot).read()
    snapshot.value["monitor_state"] = "MUTATED"

    assert runtime.get_snapshot()["monitor_state"] == "INIT"
def test_snapshot_store_returns_copy() -> None:
    source = {"state": "ACTIVE", "sample": {"gpu_count": 1}}
    snapshot = SnapshotStore(lambda: source).read()
    snapshot.value["state"] = "MUTATED"

    assert source["state"] == "ACTIVE"
