"""Read-only sources. Keep credentials and raw Agent snapshots out of the UI."""
from __future__ import annotations

import json
import logging
import math
import os
import re
import subprocess
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import yaml

from monitor import task_probe
from monitor.hub_nodes import HubNode, parse_nodes
from monitor.node_client import HttpNodeClient

ERRORS = {
    "AUTH_FAILED": "Monitor 认证失败",
    "PROTOCOL_MISMATCH": "Monitor 协议不兼容",
    "INVALID_RESPONSE": "Monitor 数据无效",
    "UNREACHABLE": "Monitor 无法连接",
    "TIMEOUT": "Monitor 连接超时",
    "NODE_ERROR": "Monitor 节点异常",
    "STALE": "Monitor 采样已过期",
}


@dataclass(frozen=True)
class Target:
    name: str
    api: HubNode | None = None
    ssh: str | None = None
    ssh_port: int | None = None


def load_targets(path: Path) -> dict[str, Target]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    rows = raw.get("nodes") if isinstance(raw, dict) else raw
    if not isinstance(rows, list) or not rows:
        raise ValueError("nodes must be a non-empty list")
    targets = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid node")
        name = row.get("name")
        alias = row.get("ssh_alias")
        port = row.get("ssh_port")
        if not isinstance(name, str) or not name.strip() or name in targets or len(name) > 100:
            raise ValueError("missing, duplicate or too long node name")
        if alias is not None and (not isinstance(alias, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", alias)):
            raise ValueError("ssh_alias must be a local SSH configuration alias")
        if port is not None and (not alias or type(port) is not int or not 1 <= port <= 65535):
            raise ValueError("invalid ssh_port")
        nodes = parse_nodes([row])
        if not nodes and not alias:
            raise ValueError("base_url or ssh_alias required")
        api = nodes[0] if nodes else None
        if api and api.timeout_seconds > 5:
            raise ValueError("controller timeout_seconds must be at most 5")
        if "token_env" in row:
            env = row["token_env"]
            if not api or api.token or not isinstance(env, str) or not os.environ.get(env, "").strip():
                raise ValueError("missing or ambiguous Monitor token environment variable")
            api = replace(api, token=os.environ[env].strip())
        targets[name] = Target(name, api, alias, port)
    return targets


def _probe_once(node: Target, *, manual_off: bool = False) -> tuple[dict, bool]:
    # Never pass a token or a remote command from YAML. Streaming a file
    # avoids Windows communicate(input=...) blocking before its timeout.
    connect_timeout = 4 if manual_off else (6 if node.api else 8)
    alive_interval = 5 if node.api or manual_off else 6
    run_timeout = 10 if manual_off else (17 if node.api else 23)
    args = ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
            "-oUpdateHostKeys=no", "-oClearAllForwardings=yes", "-oForwardAgent=no",
            f"-oConnectTimeout={connect_timeout}", f"-oServerAliveInterval={alive_interval}", "-oServerAliveCountMax=2"]
    if node.ssh_port:
        args += ["-p", str(node.ssh_port)]
    if not node.ssh:
        raise ValueError("SSH not configured")
    args += [node.ssh, "python3 -IB -"]
    with Path(task_probe.__file__).open("rb") as source:
        p = subprocess.run(args, stdin=source, capture_output=True, timeout=run_timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode:
        err_text = p.stderr.decode("utf-8", errors="replace").strip()
        logging.warning("ssh_sample %s rc=%s stderr=%s", node.name, p.returncode, err_text[:200])
        if b"Permission denied" in p.stderr:
            return {"error": "SSH 认证失败"}, False
        if b"host key" in p.stderr.lower():
            return {"error": "主机密钥异常"}, False
        return {"error": "SSH 或采集失败"}, True
    lines = p.stdout.decode("utf-8", errors="replace").strip().splitlines()
    if not lines:
        logging.warning("ssh_sample %s empty stdout", node.name)
        return {"error": "SSH 采样异常"}, True
    value = json.loads(lines[-1])
    json.dumps(value, allow_nan=False)
    value["tasks"] = [_task(task) for task in value["tasks"]]
    if "disks" in value:
        value["disks"] = _disks(value["disks"])
    if "fan_services" in value:
        value["fan_services"] = _fan_services(value["fan_services"])
    if "queue" in value:
        value["queue"] = _queue(value["queue"])
    return dict(value, source="SSH", ssh_port=node.ssh_port, seen=int(time.time())), False


def ssh_sample(node: Target, *, manual_off: bool = False) -> dict:
    attempts = 1 if (manual_off or node.api) else 2
    for attempt in range(attempts):
        try:
            res, retryable = _probe_once(node, manual_off=manual_off)
            if not retryable or attempt == attempts - 1:
                return res
            time.sleep(2)
        except subprocess.TimeoutExpired:
            logging.warning("ssh_sample %s timeout attempt=%d", node.name, attempt + 1)
            if attempt == attempts - 1:
                return {"error": "SSH 连接超时"}
            time.sleep(2)
        except (ValueError, IndexError, OSError, TypeError, KeyError, AttributeError) as exc:
            logging.warning("ssh_sample %s exc=%s attempt=%d", node.name, type(exc).__name__, attempt + 1)
            if attempt == attempts - 1:
                return {"error": "SSH 采样异常"}
            time.sleep(2)
    return {"error": "SSH 采样异常"}


def number(value: Any) -> int | float | None:
    return value if type(value) in (int, float) and math.isfinite(value) else None


def _clean_text(value: Any, limit: int = 80) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"[\r\n\t]+", " ", value).strip()[:limit]


def _disks(raw: Any) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw[:32]:
        if not isinstance(item, dict):
            continue
        mount = _clean_text(item.get("mount"), 120)
        if not mount:
            continue
        out.append({
            "mount": mount,
            "dev": _clean_text(item.get("dev"), 64),
            "kind": _clean_text(item.get("kind"), 24) or "Disk",
            "model": _clean_text(item.get("model"), 48),
            "fstype": _clean_text(item.get("fstype"), 24),
            "used_gb": number(item.get("used_gb")),
            "avail_gb": number(item.get("avail_gb")),
            "total_gb": number(item.get("total_gb")),
            "pct": number(item.get("pct")),
        })
    return out


def _fan_services(raw: Any) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw[:32]:
        if not isinstance(item, dict):
            continue
        unit = _clean_text(item.get("unit"), 80)
        if not unit:
            continue
        state = _clean_text(item.get("state"), 32) or "unknown"
        out.append({
            "unit": unit,
            "state": state,
            "expected": bool(item.get("expected")),
        })
    return out


def _queue(raw: Any) -> dict | None:
    if raw is None or not isinstance(raw, dict):
        return None
    if raw.get("error"):
        return {"error": True}
    raw_jobs = raw.get("jobs")
    if not isinstance(raw_jobs, list):
        return {"error": True}
    jobs: list[dict] = []
    for job in raw_jobs[:32]:
        if not isinstance(job, dict):
            return {"error": True}
        tag = job.get("tag")
        if not isinstance(tag, str) or not re.fullmatch(r"l[0-9]{4}_s[0-9]{1,6}", tag):
            return {"error": True}
        entry: dict[str, Any] = {"tag": tag, "done": bool(job.get("done"))}
        for field in ("updates", "validations"):
            val = job.get(field)
            if val is not None:
                if type(val) is not int or val <= 0:
                    return {"error": True}
                entry[field] = val
        jobs.append(entry)
    return {"jobs": jobs, "launcher": bool(raw.get("launcher"))}


def _task(raw: dict) -> dict:
    # Never forward arbitrary process commands, environment or path metadata.
    allowed = ("step target loss plan process_started_at stopped stage log_points rolling "
               "validation_events save_events validation_at_step pending_overhead "
               "validation_avg_seconds save_avg_seconds save_last_step completed_groups "
               "log_updated_at validation_last_at save_last_at validation_last_step "
               "validation_samples save_samples validation_last_seconds save_last_seconds "
               "queue_tag")
    result = {k: raw[k] for k in allowed.split() if k in raw}
    history = raw.get("validation_history_samples")
    if type(history) is int and history > 0 and history == raw.get("validation_samples"):
        result["validation_history_samples"] = history
    plan = raw.get("plan") or {}
    keys = ("kind unit combined val_after val_every final_val save_every save_at "
            "save_on_val estimate_save").split()
    result["plan"] = {key: plan[key] for key in keys if key in plan}
    for field in ("unit", "val_after", "val_every", "save_every"):
        value = result["plan"].get(field)
        if value is not None and (type(value) is not int or value < int(field == "unit")):
            raise ValueError("invalid schedule")
    if not all(type(n) is int for n in result["plan"].get("save_at", [])):
        raise ValueError("invalid save schedule")
    if raw.get("rolling"):
        result["rolling"] = {k: raw["rolling"][k] for k in ("start", "end", "seconds", "units")}
        if any(number(v) is None for v in result["rolling"].values()):
            raise ValueError("invalid training timing")
    if "queue_tag" in result:
        tag = result["queue_tag"]
        if not isinstance(tag, str) or not re.fullmatch(r"l[0-9]{4}_s[0-9]{1,6}", tag):
            result.pop("queue_tag", None)
    result.update(name=str(raw["name"])[:160], step=number(raw.get("step")),
                  target=number(raw.get("target")), pids=[str(i) for i in raw.get("pids", []) if str(i).isdigit()])
    return result


def normalize(status: dict, now: float) -> dict:
    sample = status["sample"]
    # Use the producer's time, never the time an HTTP request succeeded.
    stamp = datetime.fromisoformat(sample["timestamp"].replace("Z", "+00:00"))
    if not stamp.tzinfo:
        raise ValueError("missing timezone")
    seen = int(stamp.timestamp())
    if not -60 <= now - seen <= 180:
        return {"error": ERRORS["STALE"], "stale": True}
    gpus = []
    pids = set()
    for card in sample["gpus"]:
        idx = card["index"]
        if type(idx) is not int or idx < 0:
            raise ValueError("invalid GPU index")
        fields = ("temperature_c", "utilization_gpu", "memory_used_mb", "memory_total_mb",
                  "power_draw_w", "power_limit_w", "fan_speed_percent")
        gpus.append([str(idx), str(card.get("name") or "GPU"), *(number(card.get(k)) for k in fields)])
        pids.update(str(pid) for pid in card.get("compute_pids", []) if str(pid).isdigit())
    training = (sample.get("training") or {}).get("status")
    tasks = [_task(t) for t in sample.get("tasks", [])[:25]]
    if not tasks and pids:
        tasks = [dict(name="GPU 计算进程", step=None, pids=sorted(pids), target=None)]
    ram = sample.get("ram", (sample.get("system_memory") or {}).get("used_percent"))
    remote = status.get("active_alert")
    if "active_alert" not in status and str(status.get("monitor_state", "")).endswith("_ALERT"):
        remote = status["monitor_state"]
    data = {k: number(sample.get(k)) for k in ("uptime", "free", "disk", "cpu")}
    data.update(host=str(sample.get("host") or ""), boot=str(sample.get("boot") or ""),
                ram=number(ram), seen=seen, tasks=tasks, gpus=gpus, training_status=training,
                evaluation=str(sample.get("evaluation") or ""), agent_alert=remote,
                agent_low_usage=status.get("low_usage_notify_enabled") is not False,
                agent_notifies=status.get("notify_enabled") is not False and status.get("notifier_order_active") != [],
                source="Monitor" if "protocol_version" in status else "旧版 Monitor")
    if "disks" in sample:
        data["disks"] = _disks(sample["disks"])
    if "fan_services" in sample:
        data["fan_services"] = _fan_services(sample["fan_services"])
    if "queue" in sample:
        data["queue"] = _queue(sample["queue"])
    if not isinstance(data["agent_alert"], (str, type(None))) or not isinstance(training, (str, type(None))):
        raise ValueError("invalid alert or training status")
    if "tasks" not in sample:
        data["degraded"] = "无训练日志数据"
    json.dumps(data, allow_nan=False)
    return data


def sample(node: Target, *, client=None, probe: Callable = ssh_sample, manual_off: bool = False) -> dict:
    def _run_probe() -> dict:
        if manual_off and probe is ssh_sample:
            return probe(node, manual_off=True)
        return probe(node)
    if not node.api:
        return _run_probe()
    api_node = replace(node.api, timeout_seconds=min(node.api.timeout_seconds, 2)) if manual_off else node.api
    reply = (client or HttpNodeClient()).status(api_node)
    if reply.error:
        reason = ERRORS.get(reply.error.code, "Monitor 请求失败")
        if reply.error.code not in {"TIMEOUT", "UNREACHABLE", "NODE_ERROR"} or not node.ssh:
            return {"error": reason}
    else:
        try:
            data = normalize(reply.status, time.time())
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError, OSError):
            return {"error": ERRORS["INVALID_RESPONSE"]}
        reason = data.get("error")
        if not reason:
            if node.ssh and "tasks" not in reply.status["sample"]:
                extra = _run_probe()
                if "error" not in extra:
                    if data["boot"] and extra["boot"] != data["boot"]:
                        return {"error": "Monitor 与 SSH 启动标识不一致"}
                    api_sample = reply.status["sample"]
                    supplement = extra["tasks"]
                    evaluation = extra.get("evaluation", "")
                    gpu_scoped = bool(reply.status.get("config_summary", {}).get("monitor", {}).get("gpu_ids"))
                    if gpu_scoped:
                        pids = {str(pid) for card in api_sample["gpus"] for pid in card.get("compute_pids", [])}
                        supplement = [dict(task, pids=matched) for task in supplement
                                      if (matched := [str(p) for p in task.get("pids", []) if str(p) in pids])]
                        evaluation = ""
                    data.update(tasks=[_task(t) for t in supplement], evaluation=evaluation,
                                source=data["source"] + " + SSH", ssh_port=node.ssh_port)
                    for key in ("boot", "host", "uptime", "free", "disk", "cpu", "ram"):
                        if data[key] in (None, ""):
                            data[key] = extra.get(key)
                    if "disks" not in data and "disks" in extra:
                        data["disks"] = _disks(extra["disks"])
                    if "fan_services" not in data and "fan_services" in extra:
                        data["fan_services"] = _fan_services(extra["fan_services"])
                    if not gpu_scoped and "queue" not in data and "queue" in extra:
                        data["queue"] = _queue(extra["queue"])
                    data.pop("degraded", None)
                else:
                    data["degraded"] = "SSH 未能补充训练进度"
                    data["tasks_unavailable"] = True
            return data
        if not node.ssh:
            return data
    fallback = _run_probe()
    if "error" in fallback:
        return {"error": reason + "，" + fallback["error"]}
    return dict(fallback, source="SSH 回退", degraded=reason)
