"""Run an isolated local demo or an explicitly configured monitor controller."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path

import yaml

from . import sources, watch


class _ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False


def acquire_single_instance(port: int):
    """Prevent two production controllers from sharing the same loopback port and state directory."""
    if os.name == "nt":
        try:
            import win32api
            import win32event
            import winerror
        except ImportError:
            return None
        handle = win32event.CreateMutex(None, False, rf"Local\MonitorController-127.0.0.1-{port}")
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            raise SystemExit(0)
        return handle
    try:
        import fcntl
    except ImportError:
        return None
    watch.DATA.mkdir(parents=True, exist_ok=True)
    lock_file = (watch.DATA / "controller.lock").open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_file.close()
        raise SystemExit(0)
    return lock_file


def start_phone() -> None:
    try:
        from . import publish_phone

        publish_phone.on_startup(watch.stop, watch.phone_report)
    except Exception as exc:
        logging.warning("phone startup failed: %s", type(exc).__name__)
        watch.phone_report("自动发布未完成，请运行 python -m controller.publish_phone 检查")


def demo_samples(now: int) -> dict[str, dict]:
    """Deterministic simulated inputs through the normal API adapter and ETA logic."""
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat()
    tasks = [dict(name="train.py · Demo", step=12500 + now % 500, target=50000,
                  loss=0.017, pids=["1201", "1202"], plan={"kind": "basic", "val_every": 1000},
                  log_updated_at=now, process_started_at=now - 3600, validation_avg_seconds=50,
                  rolling=dict(start=now-1200, end=now, units=600, seconds=1150))]
    rows = {}
    for name, count, status in (("Studio", 2, "RUNNING"), ("Legacy", 1, "NO_JOB"),
                                ("Spark", 1, "COMPLETED"), ("Worker", 4, "SUSPECTED_STALLED")):
        busy = status == "RUNNING"
        gpus = [dict(index=i, name="GB10" if name == "Spark" else "NVIDIA GPU",
                     utilization_gpu=95-i if busy else 1, temperature_c=68+i if busy else 37,
                     power_draw_w=310 if busy else 30, power_limit_w=450 if busy else None,
                     memory_used_mb=21890 if busy else 211, memory_total_mb=32768,
                     fan_speed_percent=65 if busy else None) for i in range(count)]
        sample = dict(timestamp=stamp, host=name.lower(), boot=name, uptime=100000,
                      cpu=32, ram=48, disk=65, free=320, gpus=gpus)
        payload = {"sample": sample}
        if name != "Legacy":
            payload.update(ok=True, protocol_version=1, notify_enabled=False)
            sample.update(training={"status": status}, tasks=tasks if busy else [])
        if name == "Worker":
            payload["active_alert"] = "TRAINING_STALLED_ALERT"
        rows[name] = sources.normalize(payload, now)
    rows["Offline"] = {"error": "模拟连接超时"}
    return rows


def tick_demo() -> None:
    now = int(time.time())
    with watch.lock:
        for host, value in demo_samples(now).items():
            watch.update(host, value)
        watch.state["updated"] = now


def _demo_loop() -> None:
    while not watch.stop.wait(60):
        tick_demo()


def restore_state() -> None:
    # Do not retain credentials, or replay queued reports after an endpoint changes.
    sources_by_name = {n: [target.api.base_url if target.api else None, target.ssh, target.ssh_port]
                       for n, target in watch.TARGETS.items()}
    if watch.STATE.exists():
        try:
            saved = json.loads(watch.STATE.read_bytes())
            if not isinstance(saved, dict):
                raise ValueError("state root must be object")
        except (ValueError, OSError):
            logging.warning("corrupt state file, archiving and starting clean")
            try:
                watch.STATE.rename(watch.DATA / f"state-corrupt-{time.time_ns()}.json")
            except OSError:
                pass
            saved = None
        if saved is not None:
            old_sources = saved.get("sources")
            if old_sources == sources_by_name:
                watch.state.update(saved)
            else:
                logging.warning("inventory changed, archiving previous state and clearing queued reports")
                archive = watch.DATA / f"state-{time.time_ns()}.json"
                watch.STATE.rename(archive)
                old_sources_map = old_sources if isinstance(old_sources, dict) else {}
                kept_nodes = {
                    h: n for h, n in (saved.get("nodes") or {}).items()
                    if h in sources_by_name and old_sources_map.get(h) == sources_by_name[h]
                }
                kept_manual = {
                    h: v for h, v in (saved.get("manual_off") or {}).items()
                    if h in sources_by_name
                }
                kept_plans = []
                for p in saved.get("plans") or []:
                    if not isinstance(p, dict):
                        continue
                    hosts = [h for h in p.get("hosts", []) if h in sources_by_name]
                    if hosts:
                        kept_plans.append(dict(p, hosts=hosts))
                watch.state.update(
                    nodes=kept_nodes,
                    manual_off=kept_manual,
                    plans=kept_plans,
                    events=(saved.get("events") or [])[:150],
                    delivery_log=(saved.get("delivery_log") or [])[:50],
                    delivery=saved.get("delivery") or "",
                    pending=[],
                    outbox=[],
                    reportStatus="",
                )
    watch.state["sources"] = sources_by_name


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Monitor Controller · local dashboard")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--nodes", type=Path, help="local YAML node inventory")
    mode.add_argument("--demo", action="store_true", help="synthetic, read-only, no agents or notifications")
    parser.add_argument("--publish-phone", action="store_true", help="start optional Tailscale Funnel phone publisher")
    args = parser.parse_args(argv)
    watch.DEMO = args.demo
    if args.demo:
        tick_demo()
        watch.HOSTS = list(watch.state["nodes"])
    else:
        try:
            watch.TARGETS = sources.load_targets(args.nodes)
        except (yaml.YAMLError, OSError, ValueError) as exc:
            parser.error(str(exc) if isinstance(exc, ValueError) else "cannot read nodes YAML")
        watch.HOSTS = list(watch.TARGETS)
    port = 18896 if args.demo else 18897
    watch.ADDR = f"127.0.0.1:{port}"
    _instance_guard = None if args.demo else acquire_single_instance(port)
    server_cls = ThreadingHTTPServer if args.demo else _ExclusiveThreadingHTTPServer
    with server_cls(("127.0.0.1", port), watch.Web) as server:
        if not args.demo:
            watch.DATA.mkdir(parents=True, exist_ok=True)
            logging.basicConfig(handlers=[RotatingFileHandler(watch.DATA/"watch.log", maxBytes=500000, backupCount=2)])
            restore_state()
        worker = threading.Thread(target=_demo_loop if args.demo else watch.poll, daemon=True)
        worker.start()
        if not args.demo and args.publish_phone:
            watch.phone_report("正在检查 Tailscale")
            threading.Thread(target=start_phone, name="publish-phone", daemon=True).start()
        print(f"http://{watch.ADDR}/   http://{watch.ADDR}/mobile", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            watch.stop.set()
            worker.join(timeout=10)
            if not args.demo:
                with watch.lock:
                    watch.save()
            if hasattr(_instance_guard, "close"):
                _instance_guard.close()


if __name__ == "__main__":
    main()
