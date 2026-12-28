from pathlib import Path
import threading

from monitor.commands import Command
from monitor.runtime_service import MonitorRuntimeService
from monitor.runtime_writer import RuntimeWriter


def test_runtime_writer_serializes_parallel_commands(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")
    runtime = MonitorRuntimeService(config)
    calls = []
    lock = threading.Lock()

    def reload_config():
        with lock:
            calls.append("reload")
        return {"ok": True}

    runtime.reload_config = reload_config
    writer = RuntimeWriter(runtime)
    threads = [threading.Thread(target=lambda index=index: writer.submit(Command("config.reload", request_id=f"r{index}", source="test", actor="tester"))) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert calls == ["reload"] * 4
