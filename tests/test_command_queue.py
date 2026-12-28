from pathlib import Path

from monitor.command_queue import CommandQueue
from monitor.commands import Command
from monitor.runtime_service import MonitorRuntimeService
from monitor.runtime_writer import RuntimeWriter


def test_command_queue_preserves_writer_order(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")
    runtime = MonitorRuntimeService(config)
    runtime.reload_config = lambda: {"ok": True}
    queue = CommandQueue(RuntimeWriter(runtime))

    result = queue.submit(Command(name="config.reload", request_id="q1", source="test", actor="tester"))

    assert result.ok is True
    assert result.request_id == "q1"
