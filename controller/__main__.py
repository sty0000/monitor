"""Run an isolated local demo or an explicitly configured monitor controller."""
from __future__ import annotations

import argparse
import json
import logging
import threading
import time
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path

import yaml

from . import sources, watch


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
        saved = json.loads(watch.STATE.read_bytes())
        if saved.get("sources") == sources_by_name:
            watch.state.update(saved)
        else:
            logging.warning("inventory changed, isolating the previous state")
            archive = watch.DATA / f"state-{time.time_ns()}.json"
            watch.STATE.rename(archive)
    watch.state["sources"] = sources_by_name


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Monitor Controller · local dashboard")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--nodes", type=Path, help="local YAML node inventory")
    mode.add_argument("--demo", action="store_true", help="synthetic, read-only, no agents or notifications")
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
    with ThreadingHTTPServer(("127.0.0.1", port), watch.Web) as server:
        if not args.demo:
            watch.DATA.mkdir(parents=True, exist_ok=True)
            logging.basicConfig(handlers=[RotatingFileHandler(watch.DATA/"watch.log", maxBytes=500000, backupCount=2)])
            restore_state()
        worker = threading.Thread(target=_demo_loop if args.demo else watch.poll, daemon=True)
        worker.start()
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


if __name__ == "__main__":
    main()
