from __future__ import annotations

import hmac
import json
import logging
import queue
import threading
import time
from datetime import datetime
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import __version__
from .node_protocol import PROTOCOL_VERSION
from .collector import CollectorError, GPUCollector
from .commands import COMMAND_TIMEOUT_MESSAGES, CommandCode
from .config import AppConfig, load_config
from .hub_mirror import build_hub_mirror_client
from .metrics_sink import MetricsSink
from .runtime_events import append_runtime_event, build_runtime_event, persist_runtime_event
from .runtime_history import _history_metric_values, _parse_history_timestamp, aggregate_history_points
from .runtime_metrics import RuntimeMetrics
from .notification_service import NotificationError, build_notification_service
from .notification_policy import apply_message_template, find_escalation, recovery_alert_key
from .state_machine import (
    EvaluationResult,
    MonitorState,
    build_alert_message,
    build_recovered_message,
    can_send_recovery,
    evaluate_state,
    mark_alert_sent,
    should_send_by_global_interval,
    should_send_with_cooldown,
)

LOGGER = logging.getLogger("gpu-monitor")


class RuntimeCommandTimeout(TimeoutError):
    def __init__(self, *, started: bool) -> None:
        self.code = CommandCode.OUTCOME_UNKNOWN if started else CommandCode.TIMEOUT
        super().__init__(COMMAND_TIMEOUT_MESSAGES[self.code])


@dataclass(frozen=True)
class AlertTarget:
    key: str
    active_alert: str | None
    first_seen: float | None
    generation: int


@dataclass
class RuntimeCommand:
    action: str
    payload: dict[str, Any]
    response: queue.Queue[Any] = field(default_factory=lambda: queue.Queue(maxsize=1))
    deadline: float = field(default_factory=lambda: time.monotonic() + 15)
    alert_target: AlertTarget | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _started: bool = field(default=False, init=False)
    _cancelled: bool = field(default=False, init=False)

    def try_start(self) -> bool:
        # Claiming a command and cancelling a queued command are mutually exclusive.
        with self._lock:
            if self._cancelled or self._started:
                return False
            if time.monotonic() >= self.deadline:
                self._cancelled = True
                self.response.put_nowait(RuntimeCommandTimeout(started=False))
                return False
            self._started = True
            return True

    def wait(self) -> Any:
        try:
            result = self.response.get(timeout=max(0.0, self.deadline - time.monotonic()))
        except queue.Empty:
            with self._lock:
                if not self._started:
                    self._cancelled = True
                raise RuntimeCommandTimeout(started=self._started) from None
        if isinstance(result, Exception):
            raise result
        return result


class MonitorRuntimeService:
    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path
        self.config = load_config(config_path)
        self.started_at = time.time()
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.command_queue: queue.Queue[RuntimeCommand | None] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.collector = GPUCollector()
        self.notification_service = build_notification_service(self.config)
        self.hub_mirror = build_hub_mirror_client(self.config.hub_mirror, self.config.monitor.instance_name)
        self.metrics = RuntimeMetrics()
        self.metrics_sink = MetricsSink(self.metrics)
        self.state = MonitorState(start_ts=time.time())
        self.latest_sample: dict[str, Any] = {"timestamp": None, "gpus": [], "gpu_count": 0, "gpu_ids": []}
        self.events: deque[dict[str, Any]] = deque(maxlen=200)
        self.history: deque[dict[str, Any]] = deque(maxlen=self.config.history.max_points_memory)
        self._history_path = self._resolve_path(self.config.history.path)
        self._event_log_path = self._resolve_path(self.config.logging.event_log_path)
        self._last_history_persist_at = 0.0
        self.history_persist_error = ""
        self.event_persist_error = ""
        self.event_persist_failures = 0
        self.last_event_persist_failure_at: str | None = None
        self.last_state_name = "INIT"
        self.last_reason = "not started"
        self.last_error = ""
        self.last_error_type = ""
        self.last_error_ts: str | None = None
        self.last_sample_ts: float | None = None
        self.consecutive_failures = 0
        self.notify_enabled = self.config.notify.control.enabled
        self.low_usage_notify_enabled = self.config.notify.control.low_usage_enabled
        self.silenced_alerts_until: dict[str, float] = {}
        self.silenced_alerts_permanent: set[str] = set()
        self.acknowledged_alerts: set[str] = set()
        self._alert_generation = 0
        self._load_history()
        self.metrics.up.set(0)
        self.metrics_sink.update({"notify_enabled": self.notify_enabled, "consecutive_failures": 0})
        self._append_event("system", "runtime initialized", {"config": self.config.redacted_summary()})

    def _resolve_path(self, value: str) -> Path:
        path = Path(value)
        if path.is_absolute():
            return path
        return self.config_path.parent / path

    def _set_state_metrics(self, state_name: str) -> None:
        mapping = {
            "INIT": 0,
            "WARMUP": 1,
            "WAITING_ACTIVE": 2,
            "ARMING": 3,
            "ACTIVE": 4,
            "LOW_USAGE_ALERT": 5,
            "NO_PROCESS_ALERT": 6,
            "ERROR": 7,
            "HIGH_TEMPERATURE_ALERT": 8,
            "GPU_ERROR_ALERT": 9,
            "TRAINING_STALLED_ALERT": 10,
            "TRAINING_FAILED_ALERT": 11,
            "TRAINING_COMPLETED": 12,
        }
        self.metrics.state_code.set(mapping.get(state_name, -1))
        self.metrics.state_info.info({"name": state_name})

    def _append_event(self, kind: str, message: str, extra: dict[str, Any] | None = None) -> None:
        payload = build_runtime_event(kind, message, extra)
        append_runtime_event(self.events, self.lock, payload)
        self._persist_event(payload)
        self._mirror_event(kind, payload)

    def _mirror_event(self, kind: str, payload: dict[str, Any]) -> None:
        try:
            ok = self.hub_mirror.send_event(kind, payload)
        except Exception:  # noqa: BLE001
            ok = False
        if not ok and self.config.hub_mirror.enabled:
            LOGGER.debug("hub mirror event send failed", extra={"event_type": "hub_mirror_error", "kind": kind})

    def _load_history(self) -> None:
        if not self.config.history.enabled or not self._history_path.exists():
            return
        try:
            with self._history_path.open(encoding="utf-8", errors="replace") as stream:
                lines = deque(stream, maxlen=self.config.history.max_points_memory)
        except OSError:
            LOGGER.exception("Failed to load history", extra={"event_type": "history_load_error"})
            return
        for line in lines:
            if not line.strip():
                continue
            try:
                self.history.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    def _rotate_history_if_needed(self) -> None:
        if self.config.history.rotate_keep_files <= 0:
            return
        max_bytes = int(self.config.history.max_file_mb * 1024 * 1024)
        if not self._history_path.exists() or self._history_path.stat().st_size <= max_bytes:
            self._prune_history_by_retention()
            return
        oldest = self._history_path.with_suffix(self._history_path.suffix + f".{self.config.history.rotate_keep_files}")
        if oldest.exists():
            oldest.unlink()
        for index in range(self.config.history.rotate_keep_files - 1, 0, -1):
            source = self._history_path.with_suffix(self._history_path.suffix + f".{index}")
            if source.exists():
                source.replace(self._history_path.with_suffix(self._history_path.suffix + f".{index + 1}"))
        self._history_path.replace(self._history_path.with_suffix(self._history_path.suffix + ".1"))
        self._prune_history_by_retention()

    def _prune_history_by_retention(self) -> None:
        retention_days = self.config.history.retention_days
        if retention_days <= 0:
            return
        cutoff = time.time() - retention_days * 86400
        for path in [self._history_path, *self._history_path.parent.glob(self._history_path.name + ".*")]:
            try:
                if path.exists() and path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                LOGGER.warning("Failed to prune old history file", extra={"event_type": "history_prune_error", "path": str(path)})

    def _persist_history_point(self, point: dict[str, Any], now: float) -> None:
        if not self.config.history.enabled:
            return
        if now - self._last_history_persist_at < self.config.history.persist_interval_seconds:
            return
        try:
            self._history_path.parent.mkdir(parents=True, exist_ok=True)
            self._rotate_history_if_needed()
            with self._history_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(point, ensure_ascii=False) + "\n")
            self._last_history_persist_at = now
            self.history_persist_error = ""
        except OSError as exc:
            self.history_persist_error = str(exc)
            self._append_event("history_persist_error", str(exc))

    def _append_history(self, sample: dict[str, Any], state_name: str, reason: str) -> None:
        point = {
            "timestamp": sample.get("timestamp"),
            "state": state_name,
            "reason": reason,
            "gpus": [
                {
                    "index": gpu.get("index"),
                    "utilization_gpu": gpu.get("utilization_gpu"),
                    "memory_used_mb": gpu.get("memory_used_mb"),
                    "power_draw_w": gpu.get("power_draw_w"),
                    "temperature_c": gpu.get("temperature_c"),
                    "device_error": gpu.get("device_error"),
                }
                for gpu in sample.get("gpus", [])
            ],
            "collector_errors": sample.get("collector_errors", {}),
        }
        with self.lock:
            self.history.append(point)
        self._persist_history_point(point, time.time())

    def get_history(self, limit: int | None = None, since: str = "", gpu: int | None = None, state: str = "", bucket_seconds: int | None = None, metric: str = "utilization_gpu", agg: str = "avg") -> dict[str, Any]:
        requested_limit = limit if limit is not None else self.config.history.query_default_limit
        safe_limit = max(1, min(int(requested_limit), self.history.maxlen or self.config.history.max_points_memory))
        since_ts = _parse_history_timestamp(since) if since else None
        state_filter = state.strip().upper()
        with self.lock:
            points = list(self.history)
            events = list(self.events)[:safe_limit]
        if since_ts is not None:
            points = [point for point in points if (_parse_history_timestamp(str(point.get("timestamp") or "")) or 0) >= since_ts]
        if state_filter:
            points = [point for point in points if str(point.get("state") or "").upper() == state_filter]
        if gpu is not None:
            filtered_points = []
            for point in points:
                gpus = [item for item in point.get("gpus", []) if item.get("index") == gpu]
                if gpus:
                    copy = dict(point)
                    copy["gpus"] = gpus
                    filtered_points.append(copy)
            points = filtered_points
        result_points = points[-safe_limit:]
        result: dict[str, Any] = {"ok": True, "points": result_points, "events": events}
        if bucket_seconds is not None:
            result["aggregate"] = aggregate_history_points(result_points, metric=metric, bucket_seconds=bucket_seconds, agg=agg, gpu=gpu)
        return result

    def get_snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "ok": True,
                "protocol_version": PROTOCOL_VERSION,
                "active_alert": self.state.active_alert,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "version": __version__,
                "monitor_state": self.last_state_name,
                "reason": self.last_reason,
                "last_error": self.last_error,
                "last_error_type": self.last_error_type,
                "notify_enabled": self.notify_enabled,
                "low_usage_notify_enabled": self.low_usage_notify_enabled,
                "notifier_order_active": self.notification_service.active_channels,
                "notifier_health": self.notification_service.get_channel_health(),
                "silenced_alerts_until": dict(self.silenced_alerts_until),
                "silenced_alerts_permanent": sorted(self.silenced_alerts_permanent),
                "acknowledged_alerts": sorted(self.acknowledged_alerts),
                "config_path": str(self.config_path),
                "config_summary": self.config.redacted_summary(),
                "sample": self.latest_sample,
                "events": list(self.events),
                "interval_seconds": self.config.monitor.interval_seconds,
                "cooldown_minutes": self.config.alert.cooldown_minutes,
                "min_interval_minutes": self.config.alert.min_interval_minutes,
                "muted_gpu_error_ids": self.config.alert.gpu_error.muted_gpu_ids,
                "platform_summary": self.latest_sample.get("platform_summary", {}),
            }

    def _persist_event(self, payload: dict[str, Any]) -> None:
        error = persist_runtime_event(self._event_log_path, payload, bool(self.config.logging.event_log_path))
        with self.lock:
            self.event_persist_error = error
            if error:
                self.event_persist_failures += 1
                self.last_event_persist_failure_at = payload.get("ts") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        self.stop_event.clear()
        self.worker = threading.Thread(target=self._loop, name="gpu-monitor-runtime", daemon=True)
        self.worker.start()
        self.metrics.up.set(1)
        self._append_event("system", "runtime started")

    def stop(self) -> None:
        self.stop_event.set()
        if self.worker and self.worker.is_alive():
            self.command_queue.put(None)  # Wake an idle worker without waiting for the sampling interval.
            self.worker.join(timeout=max(5, self.config.monitor.command_timeout_seconds + 2))
        self.metrics.up.set(0)
        self._append_event("system", "runtime stopped")

    def _alert_target(self, requested: str) -> AlertTarget | None:
        with self.lock:
            active = self.state.active_alert
            key = requested or active
            if not key:
                return None
            return AlertTarget(key, active, self.state.alert_first_seen_at.get(key), self._alert_generation)

    def _submit_command(self, action: str, payload: dict[str, Any] | None = None, timeout_seconds: float = 15) -> Any:
        command = RuntimeCommand(action, dict(payload or {}), deadline=time.monotonic() + timeout_seconds)
        if action in {"acknowledge_alert", "silence_alert"}:
            target = self._alert_target(str(command.payload.get("alert_key") or "").strip())
            if target is None:
                return {"ok": False, "error": "alert_key is required"}
            command.alert_target = target
            command.payload["alert_key"] = target.key
        if self.worker is None or not self.worker.is_alive():
            self._execute_command(command)
        else:
            self.command_queue.put(command)
        return command.wait()

    def set_notify_enabled(self, enabled: bool) -> bool:
        return bool(self._submit_command("set_notify_enabled", {"enabled": enabled}))

    def set_low_usage_notify_enabled(self, enabled: bool) -> bool:
        return bool(self._submit_command("set_low_usage_notify_enabled", {"enabled": enabled}))

    def set_gpu_error_muted(self, gpu_id: int, muted: bool) -> list[int]:
        return list(self._submit_command("set_gpu_error_muted", {"gpu_id": gpu_id, "muted": muted}))

    def reload_config(self) -> dict[str, Any]:
        return dict(self._submit_command("reload_config"))

    def acknowledge_alert(self, alert_key: str, silence_minutes: float = 0) -> dict[str, Any]:
        return dict(self._submit_command("acknowledge_alert", {"alert_key": alert_key, "silence_minutes": silence_minutes}))

    def silence_alert(self, alert_key: str, mode: str) -> dict[str, Any]:
        return dict(self._submit_command("silence_alert", {"alert_key": alert_key, "mode": mode}))

    def send_test_notification(self, channel: str | None = None) -> bool:
        return bool(self._submit_command("send_test_notification", {"channel": channel}))

    def get_status(self) -> dict[str, Any]:
        return self.get_snapshot()

    def get_health(self) -> dict[str, Any]:
        with self.lock:
            runtime_thread_alive = self.worker is not None and self.worker.is_alive()
            collector_errors = dict(self.latest_sample.get("collector_errors") or {})
            notifier_health = self.notification_service.get_channel_health()
            degraded_domains: list[str] = []
            if collector_errors:
                degraded_domains.append("collector")
            if any(channel.get("status") == "error" for channel in notifier_health.values()):
                degraded_domains.append("notifier")
            if self.history_persist_error or self.event_persist_error:
                degraded_domains.append("history")
            if self.consecutive_failures:
                degraded_domains.append("runtime")
            return {
                "ok": runtime_thread_alive and not self.consecutive_failures,
                "ready": runtime_thread_alive,
                "protocol_version": PROTOCOL_VERSION,
                "version": __version__,
                "monitor_state": self.last_state_name,
                "last_sample_timestamp": self.latest_sample.get("timestamp"),
                "consecutive_failures": self.consecutive_failures,
                "last_error": self.last_error,
                "last_error_type": self.last_error_type,
                "last_error_timestamp": self.last_error_ts,
                "uptime_seconds": max(0.0, time.time() - self.started_at),
                "runtime_thread_alive": runtime_thread_alive,
                "degraded_domains": degraded_domains,
                "collector_errors": collector_errors,
                "notifier_health": notifier_health,
                "history_persist_error": self.history_persist_error,
                "event_persist_error": self.event_persist_error,
                "event_persist_failures": self.event_persist_failures,
                "last_event_persist_failure_at": self.last_event_persist_failure_at,
                "config_warnings": self.config.warnings(),
            }

    def get_metrics_payload(self) -> bytes:
        if not self.config.metrics.enabled:
            return b"# gpu_monitor_metrics disabled by config\n"
        return self.metrics.render()

    def is_authorized(self, authorization_header: str | None, write: bool) -> bool:
        auth = self.config.dashboard.auth
        if not auth.enabled:
            return True
        if not write and not auth.require_auth_for_read:
            return True
        if not authorization_header:
            return False
        scheme, separator, credential = authorization_header.strip().partition(" ")
        if scheme != "Bearer" or not separator or not credential or " " in credential:
            return False
        return hmac.compare_digest(credential, auth.token)

    def _execute_command(self, command: RuntimeCommand) -> None:
        if not command.try_start():
            return
        try:
            if command.action in {"acknowledge_alert", "silence_alert"}:
                target = command.alert_target
                if target is None or target != self._alert_target(target.key):
                    command.response.put({"ok": False, "error": "alert changed before command execution"})
                    return
                alert_key = target.key

            if command.action == "set_notify_enabled":
                enabled = bool(command.payload["enabled"])
                self.notify_enabled = enabled
                self.metrics.notify_enabled.set(1 if enabled else 0)
                self._append_event("control", f"notify enabled set to {enabled}")
                command.response.put(enabled)
                return

            if command.action == "set_low_usage_notify_enabled":
                enabled = bool(command.payload["enabled"])
                self.low_usage_notify_enabled = enabled
                self._append_event("control", f"low usage notify enabled set to {enabled}")
                command.response.put(enabled)
                return

            if command.action == "set_gpu_error_muted":
                gpu_id = int(command.payload["gpu_id"])
                muted = bool(command.payload.get("muted", True))
                current = set(self.config.alert.gpu_error.muted_gpu_ids)
                if muted:
                    current.add(gpu_id)
                else:
                    current.discard(gpu_id)
                object.__setattr__(self.config.alert.gpu_error, "muted_gpu_ids", sorted(current))
                self._append_event("control", f"gpu error alert muted={muted} gpu={gpu_id}")
                command.response.put(self.config.alert.gpu_error.muted_gpu_ids)
                return

            if command.action == "reload_config":
                new_config = load_config(self.config_path)
                old_enabled = self.notify_enabled
                old_low_usage_notify_enabled = self.low_usage_notify_enabled
                old_muted_gpu_error_ids = self.config.alert.gpu_error.muted_gpu_ids
                object.__setattr__(new_config.alert.gpu_error, "muted_gpu_ids", old_muted_gpu_error_ids)
                with self.lock:
                    self.history = deque(self.history, maxlen=new_config.history.max_points_memory)
                    self.config = new_config
                self.notification_service = build_notification_service(new_config)
                self.hub_mirror = build_hub_mirror_client(new_config.hub_mirror, new_config.monitor.instance_name)
                self._event_log_path = self._resolve_path(self.config.logging.event_log_path)
                self._history_path = self._resolve_path(self.config.history.path)
                self.notify_enabled = old_enabled
                self.low_usage_notify_enabled = old_low_usage_notify_enabled
                self.metrics_sink.update({"notify_enabled": self.notify_enabled, "consecutive_failures": 0})
                LOGGER.info("config reloaded", extra={"event_type": "config_reloaded"})
                self._append_event("control", "config reloaded", {"config": self.config.redacted_summary()})
                command.response.put({"ok": True, "config_summary": self.config.redacted_summary()})
                return

            if command.action == "acknowledge_alert":
                silence_minutes = float(command.payload.get("silence_minutes") or 0)
                if silence_minutes > 0:
                    self.silenced_alerts_until[alert_key] = time.time() + silence_minutes * 60
                else:
                    self.acknowledged_alerts.add(alert_key)
                self._append_event("alert_ack", f"acknowledged {alert_key}", {"silence_minutes": silence_minutes})
                command.response.put({"ok": True, "alert_key": alert_key, "silence_minutes": silence_minutes})
                return

            if command.action == "silence_alert":
                mode = str(command.payload.get("mode") or "").strip().lower()
                if mode == "1h":
                    self.silenced_alerts_until[alert_key] = time.time() + 3600
                    self.silenced_alerts_permanent.discard(alert_key)
                elif mode == "today":
                    now_dt = datetime.now().astimezone()
                    end_dt = now_dt.replace(hour=23, minute=59, second=59, microsecond=0)
                    self.silenced_alerts_until[alert_key] = end_dt.timestamp()
                    self.silenced_alerts_permanent.discard(alert_key)
                elif mode == "permanent":
                    self.silenced_alerts_permanent.add(alert_key)
                    self.silenced_alerts_until.pop(alert_key, None)
                elif mode == "clear":
                    self.silenced_alerts_until.pop(alert_key, None)
                    self.silenced_alerts_permanent.discard(alert_key)
                    self.acknowledged_alerts.discard(alert_key)
                else:
                    command.response.put({"ok": False, "error": "mode must be one of 1h, today, permanent, clear"})
                    return
                self._append_event("alert_silence", f"{mode} {alert_key}", {"alert": alert_key, "mode": mode})
                command.response.put({"ok": True, "alert_key": alert_key, "mode": mode, "silenced_alerts_permanent": sorted(self.silenced_alerts_permanent), "silenced_alerts_until": dict(self.silenced_alerts_until)})
                return

            if command.action == "send_test_notification":
                instance_name = self.config.monitor.instance_name
                subject = f"[GPU Monitor][{instance_name}] TEST"
                body = (
                    f"monitor: {instance_name}\n"
                    f"time(utc): {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
                    "message: test notification from runtime"
                )
                if not self.notify_enabled:
                    self._append_event("notify_skip", "notify disabled by master switch", {"subject": subject})
                    command.response.put(False)
                    return
                result = self.notification_service.send(subject, body, command.payload.get("channel"))
                self.metrics.notify_total.labels(notifier=result.notifier, outcome="success").inc()
                self._append_event("notify_sent", subject, {"notifier": result.notifier, "channel": command.payload.get("channel")})
                command.response.put(True)
                return

            command.response.put(RuntimeError(f"Unknown runtime command: {command.action}"))
        except Exception as exc:  # noqa: BLE001
            self._append_event("command_error", f"{command.action} failed: {exc}")
            command.response.put(exc)

    def _begin_alert(self, alert_key: str, now: float) -> bool:
        # Both fresh samples and runtime faults can replace the current incident.
        previous = self.state.active_alert
        if previous and previous != alert_key:
            self._finish_alert(previous)
        if alert_key == "LOW_USAGE_ALERT" and not self.low_usage_notify_enabled:
            self._append_event("notify_skip", "low usage notify disabled", {"alert": alert_key})
            return False
        with self.lock:
            self.state.active_alert = alert_key
            self.state.alert_first_seen_at.setdefault(alert_key, now)
        return not self._suppressed(alert_key, now)

    def _suppressed(self, alert_key: str, now: float) -> bool:
        silenced_until = self.silenced_alerts_until.get(alert_key)
        if silenced_until and silenced_until > now:
            self._append_event("notify_skip", "alert temporarily silenced", {"alert": alert_key})
            return True
        if silenced_until and silenced_until <= now:
            self.silenced_alerts_until.pop(alert_key, None)
        if alert_key in self.acknowledged_alerts:
            self._append_event("notify_skip", "alert acknowledged", {"alert": alert_key})
            return True
        if not self.notify_enabled:
            self._append_event("notify_skip", "notify disabled by master switch", {"alert": alert_key})
            return True
        if alert_key in self.silenced_alerts_permanent:
            self._append_event("notify_skip", "alert permanently silenced", {"alert": alert_key})
            return True
        return False

    def _deliver_alert(
        self, alert_key: str, subject: str, body: str, cooldown_seconds: float, now: float,
    ) -> None:
        """Apply the global interval once per cycle, with independent channel cooldowns."""
        if not should_send_by_global_interval(self.state, self.config.alert.min_interval_minutes * 60, now):
            return
        escalation = find_escalation(self.config, self.state, alert_key, now)
        if should_send_with_cooldown(self.state, alert_key, cooldown_seconds, now):
            try:
                result = self.notification_service.send(subject, body)
            except Exception as exc:  # noqa: BLE001
                label = "runtime_error_alert" if alert_key == "RUNTIME_ERROR_ALERT" else "alert"
                self.metrics.notify_total.labels(notifier=label, outcome="error").inc()
                self._append_event("notify_error", str(exc), {"alert": alert_key})
                LOGGER.warning("Alert notification failed", extra={"event_type": "notify_error", "alert": alert_key})
            else:
                mark_alert_sent(self.state, alert_key, now)
                self.metrics.alert_total.labels(alert_key=alert_key).inc()
                self.metrics.notify_total.labels(notifier=result.notifier, outcome="success").inc()
                self._append_event("notify_sent", subject, {"notifier": result.notifier, "alert": alert_key})
        if escalation is None:
            return
        try:
            result = self.notification_service.send(subject, body, channel_name=escalation.rule.channel)
        except Exception as exc:  # noqa: BLE001
            self.metrics.notify_total.labels(notifier="escalation", outcome="error").inc()
            self._append_event("notify_error", str(exc), {"alert": alert_key, "escalated": True})
        else:
            mark_alert_sent(self.state, escalation.key, now)
            self.metrics.notify_total.labels(notifier=result.notifier, outcome="success").inc()
            self._append_event("notify_sent", subject, {"notifier": result.notifier, "alert": alert_key, "escalated": True})

    def _maybe_send_alert(self, evaluation: EvaluationResult, sample: dict[str, Any], now: float) -> None:
        cooldown_seconds = self.config.alert.cooldown_minutes * 60
        if not evaluation.alert_key:
            return
        if not self._begin_alert(evaluation.alert_key, now):
            return
        subject, body = build_alert_message(
            self.config.monitor.instance_name,
            evaluation.alert_key,
            sample,
            evaluation.reason,
            self.config.scenario_profile,
            {
                "low_usage_hint": self.config.scenario_messages.low_usage_hint,
                "no_process_hint": self.config.scenario_messages.no_process_hint,
            },
        )
        subject, body = apply_message_template(
            self.config,
            evaluation.alert_key,
            subject,
            body,
            {"instance": self.config.monitor.instance_name, "alert": evaluation.alert_key, "reason": evaluation.reason},
        )
        self._deliver_alert(evaluation.alert_key, subject, body, cooldown_seconds, now)

    def _maybe_send_runtime_error_alert(self, now: float) -> None:
        runtime_error = self.config.alert.runtime_error
        alert_key = "RUNTIME_ERROR_ALERT"
        if not runtime_error.enabled:
            return
        if self.consecutive_failures < runtime_error.consecutive_failures:
            return
        if not self._begin_alert(alert_key, now):
            return
        cooldown_seconds = runtime_error.cooldown_minutes * 60
        subject = f"[GPU Monitor][{self.config.monitor.instance_name}] {alert_key}"
        body = "\n".join(
            [
                f"monitor: {self.config.monitor.instance_name}",
                f"time(utc): {self.last_error_ts}",
                f"alert: {alert_key}",
                f"reason: runtime cycle failed",
                f"error_type: {self.last_error_type}",
                f"consecutive_failures: {self.consecutive_failures}",
                f"last_error: {self.last_error}",
            ]
        )
        subject, body = apply_message_template(
            self.config,
            alert_key,
            subject,
            body,
            {"instance": self.config.monitor.instance_name, "alert": alert_key, "reason": "runtime cycle failed"},
        )
        self._deliver_alert(alert_key, subject, body, cooldown_seconds, now)

    def _finish_alert(self, key: str) -> None:
        with self.lock:
            self.acknowledged_alerts.discard(key)
            self.state.alert_first_seen_at.pop(key, None)
            self.state.active_alert = None
            # A repeated key is a new incident even if the wall clock was reset.
            self._alert_generation += 1

    def _maybe_send_recovery(self, sample: dict[str, Any], now: float) -> None:
        previous_alert = self.state.active_alert
        if not previous_alert:
            return
        recovery_key = recovery_alert_key(previous_alert)
        cooldown_seconds = self.config.alert.recovery.cooldown_minutes * 60
        min_interval_seconds = self.config.alert.min_interval_minutes * 60
        if (not can_send_recovery(self.config, previous_alert)
                or not self.notify_enabled
                or previous_alert in self.silenced_alerts_permanent
                or self.silenced_alerts_until.get(previous_alert, 0) > now
                or not should_send_with_cooldown(self.state, recovery_key, cooldown_seconds, now)
                or not should_send_by_global_interval(self.state, min_interval_seconds, now)):
            self._finish_alert(previous_alert)
            return
        subject, body = build_recovered_message(self.config.monitor.instance_name, previous_alert, sample)
        subject, body = apply_message_template(
            self.config,
            recovery_key,
            subject,
            body,
            {"instance": self.config.monitor.instance_name, "alert": recovery_key, "recovered_from": previous_alert},
        )
        try:
            result = self.notification_service.send(subject, body)
        except Exception as notify_exc:  # noqa: BLE001
            self.metrics.notify_total.labels(notifier="recovery", outcome="error").inc()
            self._append_event("notify_error", str(notify_exc), {"recovered_from": previous_alert})
            LOGGER.warning("Recovery notification failed", extra={"event_type": "notify_error", "recovered_from": previous_alert})
            self.state.active_alert = previous_alert
            return
        mark_alert_sent(self.state, recovery_key, now)
        self.metrics.notify_total.labels(notifier=result.notifier, outcome="success").inc()
        self._append_event("notify_sent", subject, {"notifier": result.notifier, "recovered_from": previous_alert})
        self._finish_alert(previous_alert)

    def _run_cycle(self) -> None:
        now = time.time()
        sample = self.collector.collect_sample(self.config.monitor, self.config.platform)
        evaluation = evaluate_state(self.config, self.state, sample, now=now)

        previous_state_name = self.last_state_name
        self.latest_sample = sample
        self._append_history(sample, evaluation.state_name, evaluation.reason)
        self.last_state_name = evaluation.state_name
        self.last_reason = evaluation.reason
        self.last_error = ""
        self.last_error_type = ""
        self.last_error_ts = None
        self.last_sample_ts = now
        self.consecutive_failures = 0
        self.metrics.last_sample_ts.set(now)
        self.metrics.consecutive_failures.set(0)
        self.metrics_sink.update({"notify_enabled": self.notify_enabled, "consecutive_failures": 0})
        self.metrics.update_gpu_metrics(sample)
        self.metrics.history_points.set(len(self.history))
        self.metrics.history_events.set(len(self.events))
        self.metrics.acknowledged_alerts.set(len(self.acknowledged_alerts))
        self.metrics.silenced_alerts.labels(mode="temporary").set(len(self.silenced_alerts_until))
        self.metrics.silenced_alerts.labels(mode="permanent").set(len(self.silenced_alerts_permanent))
        for notifier_name, health in self.notification_service.get_channel_health().items():
            self.metrics.notifier_health.labels(notifier=str(notifier_name)).set(1 if health.get("status") == "ok" else 0)
        self._set_state_metrics(evaluation.state_name)

        LOGGER.info(
            "monitor cycle",
            extra={
                "event_type": "monitor_cycle",
                "state": evaluation.state_name,
                "reason": evaluation.reason,
                "gpu_count": sample.get("gpu_count", 0),
            },
        )

        if evaluation.state_name != previous_state_name:
            self._append_event("state_transition", f"{previous_state_name} -> {evaluation.state_name}", {"from": previous_state_name, "to": evaluation.state_name, "reason": evaluation.reason})
        previous = self.state.active_alert
        if evaluation.alert_key:
            self._maybe_send_alert(evaluation, sample, now)
        elif previous:
            if previous in {"TRAINING_FAILED_ALERT", "TRAINING_STALLED_ALERT"}:
                recovered = (sample.get("training") or {}).get("status") in {"RUNNING", "COMPLETED"}
            else:
                recovered = previous == "RUNTIME_ERROR_ALERT" or evaluation.state_name in {"ACTIVE", "TRAINING_COMPLETED"}
            if recovered:
                self._maybe_send_recovery(sample, now)

    def _handle_cycle_error(self, exc: Exception) -> None:
        self.consecutive_failures += 1
        self.last_state_name = "ERROR"
        self.last_reason = "runtime cycle failed"
        self.last_error = str(exc)
        self.last_error_ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if isinstance(exc, CollectorError):
            self.last_error_type = exc.error_type
        elif isinstance(exc, NotificationError):
            self.last_error_type = "notification_error"
        else:
            self.last_error_type = exc.__class__.__name__.lower()
        self.metrics.collection_errors_total.labels(error_type=self.last_error_type).inc()
        self.metrics_sink.update({"consecutive_failures": self.consecutive_failures})
        self._set_state_metrics("ERROR")
        self._append_event("error", self.last_error, {"error_type": self.last_error_type, "consecutive_failures": self.consecutive_failures})
        self._maybe_send_runtime_error_alert(time.time())
        LOGGER.exception(
            "runtime cycle error",
            extra={"event_type": "runtime_error", "error_type": self.last_error_type, "state": "ERROR"},
        )

    def _loop(self) -> None:
        next_sample_at = 0.0
        while not self.stop_event.is_set():
            timeout = max(0.0, next_sample_at - time.monotonic())
            try:
                command = self.command_queue.get(timeout=timeout)
                if command is not None:
                    self._execute_command(command)
                continue
            except queue.Empty:
                pass

            try:
                self._run_cycle()
            except Exception as exc:  # noqa: BLE001
                self._handle_cycle_error(exc)
            next_sample_at = time.monotonic() + self.config.monitor.interval_seconds


