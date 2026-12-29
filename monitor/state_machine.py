from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

from .config import AppConfig
from .training_notifications import training_summary

TRAINING_ALERTS = {"TRAINING_FAILED_ALERT", "TRAINING_STALLED_ALERT"}
SEVERE_ALERTS = {"NO_PROCESS_ALERT", "RUNTIME_ERROR_ALERT", "GPU_ERROR_ALERT"} | TRAINING_ALERTS


def _fmt_value(value: Any) -> Any:
    return "N/A" if value is None else value


@dataclass
class MonitorState:
    start_ts: float
    armed: bool = False
    armed_since: float | None = None
    low_usage_since: float | None = None
    no_process_since: float | None = None
    high_temperature_since: dict[int, float] = field(default_factory=dict)
    active_alert: str | None = None
    alert_first_seen_at: dict[str, float] = field(default_factory=dict)
    last_alert_sent_at: dict[str, float] = field(default_factory=dict)
    last_any_alert_sent_at: float | None = None
    high_temperature_confirmed: set[int] = field(default_factory=set)


@dataclass(frozen=True)
class EvaluationResult:
    state_name: str
    alert_key: str | None
    reason: str


def should_send_with_cooldown(state: MonitorState, alert_key: str, cooldown_seconds: float, now: float | None = None) -> bool:
    current = time.time() if now is None else now
    last_ts = state.last_alert_sent_at.get(alert_key)
    return last_ts is None or (current - last_ts) >= cooldown_seconds


def should_send_by_global_interval(state: MonitorState, min_interval_seconds: float, now: float | None = None) -> bool:
    if min_interval_seconds <= 0:
        return True
    current = time.time() if now is None else now
    return state.last_any_alert_sent_at is None or (current - state.last_any_alert_sent_at) >= min_interval_seconds


def mark_alert_sent(state: MonitorState, alert_key: str, now: float | None = None) -> None:
    current = time.time() if now is None else now
    state.last_alert_sent_at[alert_key] = current
    state.last_any_alert_sent_at = current


def can_send_recovery(config: AppConfig, previous_alert: str | None) -> bool:
    if not previous_alert:
        return False
    if not config.alert.recovery.enabled:
        return False
    if config.alert.recovery.severe_only and previous_alert not in SEVERE_ALERTS:
        return False
    return True


def _is_low_usage(gpus: list[dict[str, Any]], config: AppConfig) -> dict[str, Any] | None:
    threshold = config.threshold.usage_percent
    candidates = [
        gpu
        for gpu in gpus
        if isinstance(gpu.get("utilization_gpu"), (int, float)) and gpu.get("utilization_gpu", -1) >= 0
    ]
    if not candidates:
        return None

    mode = config.threshold.low_usage_mode
    if mode == "any":
        for gpu in candidates:
            if gpu.get("utilization_gpu", -1) < threshold:
                return gpu
        return None

    if mode == "all":
        if all(gpu.get("utilization_gpu", -1) < threshold for gpu in candidates):
            return candidates[0]
        return None

    if mode == "majority":
        matched = [gpu for gpu in candidates if gpu.get("utilization_gpu", -1) < threshold]
        return matched[0] if len(matched) > len(candidates) / 2 else None

    primary_gpu_id = config.threshold.primary_gpu_id
    if primary_gpu_id is None:
        primary_gpu_id = config.monitor.gpu_ids[0] if config.monitor.gpu_ids else candidates[0].get("index")
    for gpu in candidates:
        if gpu.get("index") == primary_gpu_id and gpu.get("utilization_gpu", -1) < threshold:
            return gpu
    return None


def _has_gpu_device_error(gpus: list[dict[str, Any]], config: AppConfig) -> dict[str, Any] | None:
    if not config.alert.gpu_error.enabled:
        return None
    muted_gpu_ids = set(config.alert.gpu_error.muted_gpu_ids)
    for gpu in gpus:
        gpu_index = gpu.get("index")
        if gpu_index in muted_gpu_ids:
            continue
        if gpu.get("device_error"):
            return gpu
    return None


def _high_temperatures(
    state: MonitorState, gpus: list[dict[str, Any]], config: AppConfig, current: float,
) -> tuple[dict[int, float], set[int]]:
    """Track each GPU separately. Missing data breaks a pending timer but cannot prove cooling."""
    threshold = config.threshold.high_temperature_c
    duration_seconds = config.threshold.high_temperature_minutes * 60
    hot: dict[int, float] = {}

    for gpu in gpus:
        gpu_index = gpu.get("index")
        temperature_c = gpu.get("temperature_c")
        if (gpu_index is None or type(temperature_c) not in (int, float)
                or not math.isfinite(temperature_c)):
            continue
        if temperature_c > threshold:
            hot[gpu_index] = temperature_c
            since = state.high_temperature_since.setdefault(gpu_index, current)
            if (current - since) >= duration_seconds:
                state.high_temperature_confirmed.add(gpu_index)
        else:
            state.high_temperature_confirmed.discard(gpu_index)

    confirmed = state.high_temperature_confirmed
    for index in state.high_temperature_since.keys() - hot.keys() - confirmed:
        del state.high_temperature_since[index]
    return {i: temp for i, temp in hot.items() if i in confirmed}, confirmed - hot.keys()


def evaluate_state(config: AppConfig, state: MonitorState, sample: dict[str, Any], now: float | None = None) -> EvaluationResult:
    current = now or time.time()
    warmup_seconds = config.threshold.warmup_minutes * 60
    gpus = sample.get("gpus", [])

    if (current - state.start_ts) < warmup_seconds:
        state.low_usage_since = None
        state.no_process_since = None
        state.armed_since = None
        state.high_temperature_since.clear()
        state.high_temperature_confirmed.clear()
        return EvaluationResult("WARMUP", None, "still in warmup window")

    hot, missing = _high_temperatures(state, gpus, config, current)
    gpu_error = _has_gpu_device_error(gpus, config)
    if gpu_error is not None:
        details = f"gpu={gpu_error['index']} error={gpu_error['device_error']}"
        return EvaluationResult("GPU_ERROR_ALERT", "GPU_ERROR_ALERT", details)

    details = [f"gpu={index} temp={temp}C" for index, temp in hot.items()]
    details.extend(f"gpu={index} temp=unknown (high temperature unresolved)" for index in sorted(missing))
    if hot:
        details.append(f"threshold={config.threshold.high_temperature_c}C duration={config.threshold.high_temperature_minutes}m")
        return EvaluationResult("HIGH_TEMPERATURE_ALERT", "HIGH_TEMPERATURE_ALERT", " ".join(details))

    # Unavailable thermometry must not indefinitely mask a real workload fault.
    workload = _evaluate_workload(config, state, sample, current)
    if not missing:
        return workload
    if workload.alert_key:
        return EvaluationResult(workload.state_name, workload.alert_key, workload.reason + "; " + " ".join(details))
    return EvaluationResult("HIGH_TEMPERATURE_ALERT", "HIGH_TEMPERATURE_ALERT", " ".join(details))


def _evaluate_workload(config: AppConfig, state: MonitorState, sample: dict[str, Any], current: float) -> EvaluationResult:
    idle_seconds = config.threshold.idle_minutes * 60
    no_process_seconds = config.threshold.no_process_minutes * 60
    armed_stable_seconds = config.threshold.armed_stable_minutes * 60
    gpus = sample.get("gpus", [])
    all_pids = [pid for gpu in gpus for pid in gpu.get("compute_pids", [])]
    has_compute = bool(all_pids)

    training_status = (sample.get("training") or {}).get("status")
    if training_status in {"COMPLETED", "FAILED", "SUSPECTED_STALLED"}:
        state.low_usage_since = None
        state.no_process_since = None
        state.armed_since = None
        if training_status == "COMPLETED":
            state.armed = False
            return EvaluationResult("TRAINING_COMPLETED", None, "training probe reported completion")
        if training_status == "FAILED":
            return EvaluationResult("TRAINING_FAILED_ALERT", "TRAINING_FAILED_ALERT", "training probe reported failure")
        return EvaluationResult("TRAINING_STALLED_ALERT", "TRAINING_STALLED_ALERT", "training heartbeat or progress is stale")

    if "compute_apps" in (sample.get("collector_errors") or {}) or (not gpus and training_status == "UNKNOWN"):
        state.no_process_since = None
        state.low_usage_since = None
        state.armed_since = None
        return EvaluationResult("WAITING_ACTIVE", None, "compute process information unavailable")

    if has_compute and not state.armed:
        if state.armed_since is None:
            state.armed_since = current
        if (current - state.armed_since) < armed_stable_seconds:
            state.low_usage_since = None
            state.no_process_since = None
            return EvaluationResult("ARMING", None, "compute process detected, waiting for stable armed window")
        state.armed = True

    if not has_compute and not state.armed:
        state.armed_since = None
        state.low_usage_since = None
        state.no_process_since = None
        return EvaluationResult("WAITING_ACTIVE", None, "waiting for first compute process")

    if not has_compute:
        state.low_usage_since = None
        if state.no_process_since is None:
            state.no_process_since = current
        if (current - state.no_process_since) >= no_process_seconds:
            return EvaluationResult("NO_PROCESS_ALERT", "NO_PROCESS_ALERT", "armed but no compute processes for threshold duration")
        return EvaluationResult("ACTIVE", None, "armed but currently no compute process")

    state.no_process_since = None
    low_usage_gpu = _is_low_usage(gpus, config)
    if low_usage_gpu is not None:
        if state.low_usage_since is None:
            state.low_usage_since = current
        if (current - state.low_usage_since) >= idle_seconds:
            details = (
                f"gpu={low_usage_gpu['index']} util={low_usage_gpu['utilization_gpu']}% "
                f"threshold={config.threshold.usage_percent}% mode={config.threshold.low_usage_mode}"
            )
            return EvaluationResult("LOW_USAGE_ALERT", "LOW_USAGE_ALERT", details)
        return EvaluationResult("ACTIVE", None, "compute process exists but low-util duration not enough")

    state.low_usage_since = None
    return EvaluationResult("ACTIVE", None, "healthy")


def _scenario_hint(alert_key: str, scenario_profile: str) -> str:
    profile = scenario_profile.strip().lower()
    if alert_key == "LOW_USAGE_ALERT":
        if profile == "training":
            return "training hint: utilization stayed low; check whether training is stuck, data loading is blocked, or the job is waiting unexpectedly."
        if profile == "inference":
            return "inference hint: low utilization may be normal when traffic is low or the service is idle; check request rate before treating this as a failure."
        return "hint: utilization stayed below threshold; inspect workload, traffic and process state."
    if alert_key == "NO_PROCESS_ALERT":
        if profile == "training":
            return "training hint: no compute process is visible; check whether the training process exited, crashed, or failed to start."
        if profile == "inference":
            return "inference hint: no compute process is visible; check whether the serving process is still running, even if low traffic is expected."
        return "hint: no compute process is visible; inspect workload process state."
    return ""


def build_alert_message(instance_name: str, alert_key: str, sample: dict[str, Any], reason: str, scenario_profile: str = "custom", scenario_messages: dict[str, str] | None = None) -> tuple[str, str]:
    title = f"[GPU Monitor][{instance_name}] {alert_key}"
    lines = [f"monitor: {instance_name}", f"time(utc): {sample['timestamp']}", f"alert: {alert_key}", f"scenario_profile: {scenario_profile}", f"reason: {reason}"]
    if alert_key in TRAINING_ALERTS:
        lines.extend(training_summary(sample.get("training") or {}))
    messages = scenario_messages or {}
    if alert_key == "LOW_USAGE_ALERT" and messages.get("low_usage_hint"):
        hint = messages["low_usage_hint"]
    elif alert_key == "NO_PROCESS_ALERT" and messages.get("no_process_hint"):
        hint = messages["no_process_hint"]
    else:
        hint = _scenario_hint(alert_key, scenario_profile)
    if hint:
        lines.append(hint)
    lines.extend(["", "gpu snapshot:"])
    for gpu in sample.get("gpus", []):
        error_text = gpu.get("device_error") or "OK"
        lines.append(
            f"- gpu{gpu['index']}: util={_fmt_value(gpu.get('utilization_gpu'))}%, mem={_fmt_value(gpu.get('memory_used_mb'))}MB, power={_fmt_value(gpu.get('power_draw_w'))}W, temp={_fmt_value(gpu.get('temperature_c'))}C, pids={gpu['compute_pids']}, error={error_text}"
        )
    return title, "\n".join(lines)


def build_recovered_message(instance_name: str, previous_alert: str, sample: dict[str, Any]) -> tuple[str, str]:
    title = f"[GPU Monitor][{instance_name}] RECOVERED"
    training = sample.get("training") or {}
    lines = [
        f"monitor: {instance_name}",
        f"time(utc): {sample['timestamp']}",
        f"recovered_from: {previous_alert}",
        "status: training completed" if training.get("status") == "COMPLETED" else "status: active and healthy",
        *(training_summary(training) if previous_alert in TRAINING_ALERTS else []),
        "",
        "gpu snapshot:",
    ]
    for gpu in sample.get("gpus", []):
        error_text = gpu.get("device_error") or "OK"
        lines.append(
            f"- gpu{gpu['index']}: util={_fmt_value(gpu.get('utilization_gpu'))}%, mem={_fmt_value(gpu.get('memory_used_mb'))}MB, power={_fmt_value(gpu.get('power_draw_w'))}W, temp={_fmt_value(gpu.get('temperature_c'))}C, pids={gpu['compute_pids']}, error={error_text}"
        )
    return title, "\n".join(lines)


