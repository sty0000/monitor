from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from monitor.runtime_service import MonitorRuntimeService
from monitor.state_machine import EvaluationResult


@pytest.fixture(params=["HIGH_TEMPERATURE_ALERT", "RUNTIME_ERROR_ALERT"])
def alert(request, tmp_path: Path):
    key = request.param
    config = tmp_path / "config.yaml"
    config.write_text(f"""
monitor:
  instance_name: test
dashboard:
  auth:
    enabled: false
alert:
  cooldown_minutes: 30
  min_interval_minutes: 3
  runtime_error:
    enabled: true
    consecutive_failures: 2
    cooldown_minutes: 30
notify:
  control:
    enabled: true
  escalation:
    enabled: true
    rules:
      - alert: {key}
        after_minutes: 10
        channel: telegram
        cooldown_minutes: 30
""", encoding="utf-8")
    runtime = MonitorRuntimeService(config)
    runtime.consecutive_failures = 2
    runtime.notification_service = Mock()
    runtime.notification_service.send.return_value.notifier = "fake"

    def tick(now):
        if key == "RUNTIME_ERROR_ALERT":
            runtime._maybe_send_runtime_error_alert(now)
        else:
            runtime._maybe_send_alert(EvaluationResult(key, key, "hot"), {"timestamp": "t", "gpus": []}, now)

    return runtime, key, tick


def test_upgrade_during_primary_cooldown(alert):
    runtime, key, tick = alert
    send = runtime.notification_service.send
    for now in [0, 599, 600, 800, 1799, 1800]:
        tick(now)
    assert [call.kwargs.get("channel_name") for call in send.call_args_list] == [None, "telegram", None]
    assert runtime.state.last_alert_sent_at[key] == 1800
    assert runtime.state.last_alert_sent_at[f"ESCALATED:{key}:telegram"] == 600


def test_failed_primary_does_not_prevent_due_upgrade(alert):
    runtime, key, tick = alert
    send = runtime.notification_service.send
    send.side_effect = [RuntimeError("offline"), RuntimeError("offline"), Mock(notifier="telegram")]
    tick(100)
    tick(700)
    assert send.call_count == 3
    assert send.call_args.kwargs["channel_name"] == "telegram"
    assert key not in runtime.state.last_alert_sent_at
    assert runtime.state.last_alert_sent_at[f"ESCALATED:{key}:telegram"] == 700


def test_upgrade_honors_global_interval_and_suppression(alert):
    runtime, key, tick = alert
    tick(100)
    runtime.state.last_any_alert_sent_at = 650
    tick(700)
    runtime.acknowledged_alerts.add(key)
    tick(850)
    runtime.acknowledged_alerts.clear()
    runtime.silenced_alerts_until[key] = 950
    tick(900)
    assert runtime.notification_service.send.call_count == 1
    tick(950)
    assert runtime.notification_service.send.call_args.kwargs["channel_name"] == "telegram"
