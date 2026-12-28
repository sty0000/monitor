from pathlib import Path

from monitor.commands import Command
from monitor.runtime_service import MonitorRuntimeService
from monitor.runtime_writer import RuntimeWriter


def test_runtime_writer_uses_existing_single_writer(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")
    runtime = MonitorRuntimeService(config)
    runtime.reload_config = lambda: {"ok": True, "reloaded": True}

    result = RuntimeWriter(runtime).submit(Command(name="config.reload", request_id="r1", source="test", actor="tester"))

    assert result.ok is True
    assert result.request_id == "r1"
    assert result.data["reloaded"] is True
