from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from monitor.commands import Command
from monitor.control_service import RuntimeControlService
from monitor.dashboard import create_app
from monitor.hub import HubNode, create_app as create_hub
from monitor.hub_client import post_json
from monitor.runtime_service import MonitorRuntimeService, RuntimeCommand, RuntimeCommandTimeout


@pytest.fixture
def runtime(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")
    service = MonitorRuntimeService(config)
    service.worker = Mock()
    service.worker.is_alive.return_value = True
    service.state.active_alert = "HIGH_TEMPERATURE_ALERT"
    service.state.alert_first_seen_at["HIGH_TEMPERATURE_ALERT"] = 10
    return service


@pytest.mark.parametrize("action,options", [
    ("acknowledge_alert", {}),
    ("acknowledge_alert", {"silence_minutes": 5}),
    ("silence_alert", {"mode": "1h"}),
    ("silence_alert", {"mode": "permanent"}),
])
@pytest.mark.parametrize("transition", ["switch", "recover", "new_instance", "same_timestamp"])
def test_queued_alert_commands_cannot_change_incident(runtime, monkeypatch, action, options, transition):
    key = runtime.state.active_alert

    def consume(command):
        assert command.payload["alert_key"] == key
        if transition == "switch":
            runtime.state.active_alert = "GPU_ERROR_ALERT"
        elif transition == "new_instance":
            runtime.state.alert_first_seen_at[key] = 20
        else:
            runtime._finish_alert(key)
            if transition == "same_timestamp":
                runtime.state.active_alert = key
                runtime.state.alert_first_seen_at[key] = 10
        runtime._execute_command(command)

    monkeypatch.setattr(runtime.command_queue, "put", consume)
    requested = key if transition == "new_instance" else ""
    result = runtime._submit_command(action, {"alert_key": requested, **options})
    assert not result["ok"] and "alert changed" in result["error"]
    assert not runtime.acknowledged_alerts
    assert not runtime.silenced_alerts_until
    assert not runtime.silenced_alerts_permanent


def test_no_current_alert_is_rejected_before_queueing(runtime):
    runtime._finish_alert(runtime.state.active_alert)
    assert not runtime.acknowledge_alert("")["ok"]
    assert not runtime.silence_alert("", "permanent")["ok"]
    assert runtime.command_queue.empty()


def test_successful_queued_commands_keep_explicit_and_current_targets(runtime, monkeypatch):
    monkeypatch.setattr(runtime.command_queue, "put", runtime._execute_command)
    assert runtime.acknowledge_alert("")["ok"]
    assert runtime.acknowledged_alerts == {"HIGH_TEMPERATURE_ALERT"}
    assert runtime.silence_alert("GPU_ERROR_ALERT", "permanent")["ok"]
    assert runtime.silenced_alerts_permanent == {"GPU_ERROR_ALERT"}
    assert runtime.silence_alert("GPU_ERROR_ALERT", "clear")["ok"]
    assert not runtime.silenced_alerts_permanent


def test_waiter_timeout_cancels_before_writer_can_start(runtime):
    with pytest.raises(RuntimeCommandTimeout) as error:
        runtime._submit_command("acknowledge_alert", timeout_seconds=0)
    assert error.value.code == "TIMEOUT"
    pending = runtime.command_queue.get_nowait()
    assert pending.alert_target.key == "HIGH_TEMPERATURE_ALERT"
    pending.deadline = float("inf")  # Cancellation alone must prevent execution.
    runtime._execute_command(pending)
    assert not runtime.acknowledged_alerts


def test_writer_checks_deadline_independently_of_waiter(runtime):
    command = RuntimeCommand("set_notify_enabled", {"enabled": not runtime.notify_enabled}, deadline=0)
    runtime._execute_command(command)
    with pytest.raises(RuntimeCommandTimeout) as error:
        command.wait()
    assert error.value.code == "TIMEOUT"
    assert runtime.notify_enabled != command.payload["enabled"]


def test_in_flight_timeout_does_not_retry_or_cancel_started_work(runtime, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def fake_send(*args):
        started.set()
        assert release.wait(timeout=5)
        return Mock(notifier="fake")

    runtime.notify_enabled = True
    runtime.notification_service = Mock()
    runtime.notification_service.send.side_effect = fake_send
    with ThreadPoolExecutor(max_workers=1) as writer:
        def consume(command):
            writer.submit(runtime._execute_command, command)
            assert started.wait(timeout=5)
            command.deadline = 0

        monkeypatch.setattr(runtime.command_queue, "put", consume)
        try:
            with pytest.raises(RuntimeCommandTimeout) as error:
                runtime.send_test_notification()
            assert error.value.code == "OUTCOME_UNKNOWN"
        finally:
            release.set()
    runtime.notification_service.send.assert_called_once()
    assert runtime.events[0]["kind"] == "notify_sent"


@pytest.mark.parametrize("started,code", [(False, "TIMEOUT"), (True, "OUTCOME_UNKNOWN")])
def test_timeout_status_reaches_dashboard_and_command_audit(runtime, monkeypatch, started, code):
    def expire(command):
        if started:
            assert command.try_start()
        command.deadline = 0

    monkeypatch.setattr(runtime.command_queue, "put", expire)
    client = create_app(runtime).test_client()
    for url in ["/api/acknowledge-alert", "/api/alert-silence", "/api/notify", "/api/reload-config"]:
        response = client.post(url, json={"mode": "1h"}, headers={"X-Request-ID": "test-1"})
        assert response.status_code == 504
        assert response.get_json()["code"] == code
        assert runtime.events[0]["extra"]["code"] == code
        assert runtime.events[0]["extra"]["request_id"] == "test-1"


def test_stale_command_is_rejected_without_clearing_later_silence(runtime, monkeypatch):
    def consume(command):
        runtime._finish_alert(runtime.state.active_alert)
        runtime.state.active_alert = "GPU_ERROR_ALERT"
        runtime.silenced_alerts_permanent.add("GPU_ERROR_ALERT")
        runtime._execute_command(command)

    monkeypatch.setattr(runtime.command_queue, "put", consume)
    result = RuntimeControlService(runtime).execute(Command("alert.silence", {"mode": "clear"}, request_id="clear"))
    assert not result.ok and result.code == "COMMAND_REJECTED"
    assert runtime.silenced_alerts_permanent == {"GPU_ERROR_ALERT"}


NODE = HubNode("node-a", "http://node.invalid")


@pytest.mark.parametrize("code", ["TIMEOUT", "OUTCOME_UNKNOWN"])
def test_hub_forwards_known_timeout_codes_without_node_error_text(monkeypatch, code):
    def timeout(*args, **kwargs):
        body = json.dumps({"ok": False, "code": code, "error": "mock-sensitive"}).encode()
        raise urllib.error.HTTPError(NODE.base_url, 504, "timeout", {}, io.BytesIO(body))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", timeout)
    client = create_hub([NODE], auth_token="test").test_client()
    response = client.post("/api/hub/command", json={"text": "node-a ack"}, headers={"Authorization": "Bearer test"})
    assert not response.get_json()["ok"]
    assert response.get_json()["code"] == code
    assert "mock-sensitive" not in response.get_data(as_text=True)


@pytest.mark.parametrize("body", [b'{"ok":false,"code":"other"}', b'{"code":"TIMEOUT"}', b"x" * 2048])
def test_hub_ignores_other_http_errors(monkeypatch, body):
    def timeout(*args, **kwargs):
        raise urllib.error.HTTPError(NODE.base_url, 504, "timeout", {}, io.BytesIO(body))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", timeout)
    assert post_json(NODE, "/api/acknowledge-alert", {}) == (False, {"code": "NODE_ERROR", "error": "HTTP 504"})


@pytest.mark.parametrize("path", ["/api/alert-silence", "/api/acknowledge-alert"])
def test_hub_network_timeout_does_not_imply_cancellation(monkeypatch, path):
    send = Mock(side_effect=urllib.error.URLError(TimeoutError("mock-sensitive")))
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", send)
    ok, result = post_json(NODE, path, {})
    assert not ok and result["code"] == "OUTCOME_UNKNOWN"
    assert "mock-sensitive" not in result["error"]
    send.assert_called_once()
