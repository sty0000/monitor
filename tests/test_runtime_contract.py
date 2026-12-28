from pathlib import Path

from monitor.runtime_service import MonitorRuntimeService


def _config(path: Path) -> None:
    path.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")


def test_runtime_service_start_stop_contract(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    _config(config)
    runtime = MonitorRuntimeService(config)

    runtime.collector.collect_sample = lambda *args: {"gpus": []}
    runtime.start()
    assert runtime.worker is not None
    assert runtime.worker.is_alive()
    runtime.stop()
    assert runtime.stop_event.is_set()
    assert not runtime.worker.is_alive()


def test_runtime_service_start_is_idempotent(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    _config(config)
    runtime = MonitorRuntimeService(config)

    runtime.collector.collect_sample = lambda *args: {"gpus": []}
    runtime.start()
    worker = runtime.worker
    runtime.start()

    assert runtime.worker is worker
    runtime.stop()
