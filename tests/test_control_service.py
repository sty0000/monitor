from pathlib import Path

from monitor.commands import Command, CommandCode
from monitor.config import load_config
from monitor.control_service import RuntimeControlService, RuntimeQueryService
from monitor.runtime_events import build_runtime_event
from monitor.runtime_service import MonitorRuntimeService


def _config(path: Path) -> None:
    path.write_text('dashboard:\n  auth:\n    enabled: false\n', encoding='utf-8')


def test_runtime_event_redacts_sensitive_command_data() -> None:
    event = build_runtime_event("control", "command", {"request_id": "req-1", "token": "secret", "nested": {"authorization": "Bearer secret"}})

    assert event["extra"] == {"request_id": "req-1", "token": "***", "nested": {"authorization": "***"}}


    assert CommandCode.OK == "OK"


def test_runtime_control_service_maps_notify_command(tmp_path: Path) -> None:
    path = tmp_path / 'config.yaml'
    _config(path)
    runtime = MonitorRuntimeService(path)
    service = RuntimeControlService(runtime)
    runtime.set_notify_enabled = lambda enabled: enabled

    result = service.execute(Command(name='notify.enable', request_id='req-1', source='test', actor='tester'))

    assert result.ok is True
    assert result.code == 'OK'
    assert result.request_id == 'req-1'
    assert result.data == {'enabled': True}


def test_runtime_control_service_records_deidentified_command_event(tmp_path: Path) -> None:
    path = tmp_path / 'config.yaml'
    _config(path)
    runtime = MonitorRuntimeService(path)
    runtime.set_notify_enabled = lambda enabled: enabled

    result = RuntimeControlService(runtime).execute(
        Command(name='notify.enable', request_id='req-audit', source='cli', actor='operator')
    )

    assert result.ok is True
    event = runtime.events[0]
    assert event['kind'] == 'command'
    assert event['extra'] == {'request_id': 'req-audit', 'source': 'cli', 'actor': 'operator', 'command': 'notify.enable', 'code': 'OK', 'ok': True}


    path = tmp_path / 'config.yaml'
    _config(path)
    service = RuntimeControlService(MonitorRuntimeService(path))

    result = service.execute(Command(name='notify.enable'))

    assert result.ok is False
    assert result.code == CommandCode.INVALID_COMMAND


    path = tmp_path / 'config.yaml'
    _config(path)
    result = RuntimeControlService(MonitorRuntimeService(path)).execute(
        Command(name='shell.exec', request_id='req-2', source='test', actor='tester')
    )

    assert result.ok is False
    assert result.code == 'UNKNOWN_COMMAND'


def test_runtime_query_service_reads_runtime_snapshots(tmp_path: Path) -> None:
    path = tmp_path / 'config.yaml'
    _config(path)
    runtime = MonitorRuntimeService(path)
    query = RuntimeQueryService(runtime)

    assert query.status()['monitor_state'] == 'INIT'
    assert query.health()['ok'] is False
