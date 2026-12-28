from pathlib import Path

from monitor.commands import Command
from monitor.runtime_engine import RuntimeEngine
from monitor.runtime_service import MonitorRuntimeService
from monitor.runtime_writer import RuntimeWriter


def test_runtime_engine_lifecycle_and_submit(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")
    runtime = MonitorRuntimeService(config)
    runtime.reload_config = lambda: {"ok": True}
    engine = RuntimeEngine(RuntimeWriter(runtime))

    result = engine.submit(Command(name="config.reload", request_id="e1", source="test", actor="tester"))

    assert engine.started is True
    assert result.ok is True
    engine.stop()
    assert engine.started is False
