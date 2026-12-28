from monitor.metrics_sink import MetricsSink
from monitor.runtime_metrics import RuntimeMetrics


def test_metrics_sink_updates_runtime_values() -> None:
    metrics = RuntimeMetrics()
    MetricsSink(metrics).update({"notify_enabled": True, "consecutive_failures": 2})

    assert metrics.notify_enabled._value.get() == 1
    assert metrics.consecutive_failures._value.get() == 2
