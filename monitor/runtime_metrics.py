from __future__ import annotations

from typing import Any

from prometheus_client import CollectorRegistry, Counter, Gauge, Info, generate_latest

from . import __version__
from .telemetry_schema import ADVANCED_TELEMETRY_FIELDS, normalize_advanced_telemetry


class RuntimeMetrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.up = Gauge("gpu_monitor_up", "Runtime liveness", registry=self.registry)
        self.notify_enabled = Gauge("gpu_monitor_notify_enabled", "Notification master switch", registry=self.registry)
        self.last_sample_ts = Gauge("gpu_monitor_last_sample_timestamp_seconds", "Last sample timestamp", registry=self.registry)
        self.consecutive_failures = Gauge("gpu_monitor_consecutive_failures", "Consecutive collection failures", registry=self.registry)
        self.state_code = Gauge("gpu_monitor_state_code", "Runtime state code", registry=self.registry)
        self.state_info = Info("gpu_monitor_state", "Runtime state details", registry=self.registry)
        self.version_info = Info("gpu_monitor_version", "Monitor version", registry=self.registry)
        self.version_info.info({"version": __version__})
        self.alert_total = Counter("gpu_monitor_alert_total", "Alerts emitted", ["alert_key"], registry=self.registry)
        self.notify_total = Counter("gpu_monitor_notify_total", "Notification attempts", ["notifier", "outcome"], registry=self.registry)
        self.collection_errors_total = Counter("gpu_monitor_collection_errors_total", "Collection errors", ["error_type"], registry=self.registry)
        self.history_points = Gauge("gpu_monitor_history_points", "History points kept in memory", registry=self.registry)
        self.history_events = Gauge("gpu_monitor_history_events", "Runtime events kept in memory", registry=self.registry)
        self.acknowledged_alerts = Gauge("gpu_monitor_acknowledged_alerts", "Acknowledged active alerts", registry=self.registry)
        self.silenced_alerts = Gauge("gpu_monitor_silenced_alerts", "Silenced alerts", ["mode"], registry=self.registry)
        self.notifier_health = Gauge("gpu_monitor_notifier_health", "Notifier health status", ["notifier"], registry=self.registry)
        self.gpu_utilization = Gauge("gpu_monitor_gpu_utilization_percent", "GPU utilization percent", ["gpu", "uuid"], registry=self.registry)
        self.gpu_memory_used = Gauge("gpu_monitor_gpu_memory_used_mb", "GPU memory used in MiB", ["gpu", "uuid"], registry=self.registry)
        self.gpu_memory_total = Gauge("gpu_monitor_gpu_memory_total_mb", "GPU memory total in MiB", ["gpu", "uuid"], registry=self.registry)
        self.gpu_power_draw = Gauge("gpu_monitor_gpu_power_draw_watts", "GPU power draw in watts", ["gpu", "uuid"], registry=self.registry)
        self.gpu_temperature = Gauge("gpu_monitor_gpu_temperature_celsius", "GPU temperature in Celsius", ["gpu", "uuid"], registry=self.registry)
        self.gpu_device_error = Gauge("gpu_monitor_gpu_device_error", "GPU device error flag", ["gpu", "uuid"], registry=self.registry)
        self.gpu_dcgm_metric = Gauge("gpu_monitor_gpu_dcgm_metric", "Best-effort DCGM extra metric", ["gpu", "uuid", "field"], registry=self.registry)
        self.advanced_gpu_metrics = {
            field.key: Gauge(field.metric_name, field.description, ["gpu", "uuid"], registry=self.registry)
            for field in ADVANCED_TELEMETRY_FIELDS
        }

    def update_gpu_metrics(self, sample: dict[str, Any]) -> None:
        for gpu in sample.get("gpus", []):
            gpu_label = str(gpu.get("index"))
            uuid = str(gpu.get("uuid") or "")
            values = [
                (self.gpu_utilization, gpu.get("utilization_gpu")),
                (self.gpu_memory_used, gpu.get("memory_used_mb")),
                (self.gpu_memory_total, gpu.get("memory_total_mb")),
                (self.gpu_power_draw, gpu.get("power_draw_w")),
                (self.gpu_temperature, gpu.get("temperature_c")),
            ]
            for gauge, value in values:
                if value is not None:
                    gauge.labels(gpu=gpu_label, uuid=uuid).set(float(value))
            self.gpu_device_error.labels(gpu=gpu_label, uuid=uuid).set(1 if gpu.get("device_error") else 0)
            dcgm_values = gpu.get("dcgm") or {}
            for field_name, value in dcgm_values.items():
                if isinstance(value, (int, float)):
                    self.gpu_dcgm_metric.labels(gpu=gpu_label, uuid=uuid, field=str(field_name)).set(float(value))
            for field_name, value in normalize_advanced_telemetry(dcgm_values).items():
                self.advanced_gpu_metrics[field_name].labels(gpu=gpu_label, uuid=uuid).set(value)

    def render(self) -> bytes:
        return generate_latest(self.registry)
