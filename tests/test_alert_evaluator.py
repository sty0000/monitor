import time

from monitor.alert_evaluator import AlertEvaluator
from monitor.config import AppConfig, DashboardAuthConfig, DashboardConfig
from monitor.state_machine import MonitorState, evaluate_state


def test_alert_evaluator_returns_outcome_and_event() -> None:
    config = AppConfig(dashboard=DashboardConfig(auth=DashboardAuthConfig(enabled=False)))
    state = MonitorState(start_ts=time.time())
    outcome = AlertEvaluator(evaluate_state).evaluate(config, state, {"gpus": []})

    assert outcome.result.state_name == "WARMUP"
    assert outcome.events[0]["kind"] == "alert_evaluated"
    assert outcome.notification is None
