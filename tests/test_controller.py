"""Loopback contract and failure tests. No GPU, remote hosts or notifications."""
from __future__ import annotations

import http.client
import json
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import Mock

import pytest
from flask import Flask, jsonify
from werkzeug.serving import make_server

from controller import mobile, reports, sources, watch
from controller.__main__ import demo_samples, tick_demo
from monitor import task_probe
from monitor.control_service import RuntimeQueryService
from monitor.dashboard import create_app
from monitor.hub_nodes import HubNode
from monitor.hub_summary import collect_nodes
from monitor.runtime_service import MonitorRuntimeService


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(watch, "KEY", tmp_path / "unused.dpapi")
    monkeypatch.setattr(watch, "DATA", tmp_path)
    monkeypatch.setattr(watch, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(watch, "state", dict(nodes={}, events=[], pending=[], updated=0,
                                            delivery="", error="", plans=[], outbox=[], reportStatus=""))
    monkeypatch.setattr(watch, "push", Mock(side_effect=AssertionError("external notification")))
    monkeypatch.setenv("NO_PROXY", "*")
    for key in ("GPU_MONITOR_DASHBOARD_AUTH_TOKEN", "GPU_MONITOR_NOTIFY_ENABLED"):
        monkeypatch.delenv(key, raising=False)


def config(tmp_path):
    path = tmp_path / "test.yaml"
    path.write_text("""
monitor:
  interval_seconds: 1
dashboard:
  auth:
    enabled: true
    require_auth_for_read: true
    token: 'local-fixture-only'
notify:
  control:
    enabled: false
threshold:
  warmup_minutes: 0
alert:
  min_interval_minutes: 0
""", encoding="utf-8")
    return path


@contextmanager
def serving(server):
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


def reading(now, count=1):
    return dict(timestamp=datetime.fromtimestamp(now, timezone.utc).isoformat(), boot="boot-1",
                cpu=31, ram=59, disk=73, free=120, host="node", uptime=8000, gpu_count=count,
                gpu_ids=list(range(count)), training={"status": "RUNNING"},
                gpus=[dict(index=i, name="GPU", temperature_c=64, utilization_gpu=92,
                           memory_total_mb=24576, memory_used_mb=12500, power_draw_w=300,
                           power_limit_w=400, compute_pids=[12+i]) for i in range(count)])


def test_agent_and_legacy_over_loopback(tmp_path, monkeypatch):
    now = int(time.time())
    data = reading(now, 4)
    log = tmp_path / "progress.log"
    rows = [dict(time=datetime.fromtimestamp(now-1200+60*i, timezone.utc).isoformat(),
                 update=i*30, loss=0.04, seconds=60) for i in range(21)]
    log.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
    plan = dict(kind="json", unit=1, val_every=1000)
    task = dict(task_probe.latest(log, plan, now), name="training", target=2000, plan=plan,
                pids=["12", "13", "14", "15"], private_env="not-for-dashboard")
    data.update(tasks=[task], evaluation="")
    runtime = MonitorRuntimeService(config(tmp_path))
    runtime.collector.collect_sample = Mock(return_value=data)
    old = Flask("legacy")
    sample = reading(now)
    for key in ("cpu", "disk", "ram", "host", "boot", "training"):
        sample.pop(key)
    sample["gpus"][0].pop("power_limit_w")
    old.add_url_rule("/api/health", "health", lambda: jsonify(ok=True))
    old.add_url_rule("/api/status", "status", lambda: jsonify(sample=sample, notify_enabled=True))
    runtime.start()
    try:
        with serving(make_server("127.0.0.1", 0, create_app(runtime))) as new_port, \
             serving(make_server("127.0.0.1", 0, old)) as old_port:
            new = HubNode("new", f"http://127.0.0.1:{new_port}", token="local-fixture-only")
            legacy = HubNode("old", f"http://127.0.0.1:{old_port}")
            assert collect_nodes([new, legacy])["ok"]
            no_ssh = Mock(side_effect=AssertionError("unexpected SSH"))
            result = sources.sample(sources.Target("new", new, "alias"), probe=no_ssh)
            assert result["source"] == "Monitor"
            assert len(result["gpus"]) == 4 and result["gpus"][0][7] == 400
            watch.update("new", result)
            current = watch.state["nodes"]["new"]["tasks"][0]
            assert current["compute_eta_seconds"] == 2800
            assert current["wall_eta_seconds"] is None
            assert "validation" in current["eta_incomplete"]
            watch.append_eta_history(watch.state["nodes"], now)
            line = json.loads(next(tmp_path.glob("eta-*.jsonl")).read_text(encoding="utf-8"))
            assert line["compute_eta_seconds"] == 2800 and line["wall_finish_local"] is None
            legacy_value = sources.sample(sources.Target("old", legacy), probe=no_ssh)
            assert legacy_value["source"] == "旧版 Monitor"
            assert legacy_value["gpus"][0][7] is None
            watch.update("old", legacy_value)
            extra = Mock(return_value=dict(boot="oldboot", tasks=[task], cpu=12))
            hybrid = sources.sample(sources.Target("old", legacy, "legacy"), probe=extra)
            assert hybrid["source"] == "旧版 Monitor + SSH" and hybrid["cpu"] == 12
            extra.assert_called_once()
            denied = sources.sample(sources.Target("new", HubNode("new", new.base_url), "alias"), probe=no_ssh)
            assert denied["error"] == "Monitor 认证失败"
            assert "local-fixture-only" not in json.dumps(watch.state)
            assert "not-for-dashboard" not in json.dumps(watch.state)
            assert "运行中" in mobile.card("new", result)
    finally:
        runtime.stop()


def test_offline_demo_loopback(monkeypatch):
    monkeypatch.setattr(watch, "DEMO", True)
    monkeypatch.setattr(watch, "sample", Mock(side_effect=AssertionError("real sample")))
    tick_demo()
    monkeypatch.setattr(watch, "HOSTS", list(watch.state["nodes"]))
    with serving(ThreadingHTTPServer(("127.0.0.1", 0), watch.Web)) as port:
        monkeypatch.setattr(watch, "ADDR", f"127.0.0.1:{port}")
        for path in ("/", "/api", "/mobile"):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request("GET", path)
            response = conn.getresponse()
            body = response.read().decode()
            assert response.status == 200
            if path == "/api":
                data = json.loads(body)
                assert data["demo"] and not data["enabled"]
                assert data["nodes"]["Offline"]["error"]
                assert data["nodes"]["Studio"]["tasks"][0]["wall_eta_seconds"] > 0
            elif path == "/mobile":
                assert mobile.ORDER_CSP in response.headers["Content-Security-Policy"]
                assert "本机模拟" in body and "Spark" in body
            conn.close()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/bot", b"{}", {"X-Cluster": "watch", "Origin": "http://"+watch.ADDR})
        assert conn.getresponse().status == 403
        conn.close()
    watch.push.assert_not_called()
    assert not watch.STATE.exists()


def test_inventory_validation(tmp_path, monkeypatch):
    inv = tmp_path / "nodes.yaml"
    inv.write_text("nodes:\n- {name: A, base_url: 'http://127.0.0.1:8090', token_env: TEST_AGENT}\n"
                   "- {name: B, ssh_alias: gpu-test, ssh_port: 2222}\n")
    monkeypatch.delenv("TEST_AGENT", raising=False)
    with pytest.raises(ValueError):
        sources.load_targets(inv)
    monkeypatch.setenv("TEST_AGENT", "private-env-test")
    nodes = sources.load_targets(inv)
    assert nodes["A"].api.token == "private-env-test"
    assert "private-env-test" not in repr(nodes)
    assert nodes["B"].ssh_port == 2222 and nodes["B"].api is None
    for bad in ("- {name: A, ssh_alias: '-F'}", "- {name: A}", "- {name: A, ssh_alias: a}\n- {name: A, ssh_alias: b}"):
        inv.write_text(bad)
        with pytest.raises(ValueError):
            sources.load_targets(inv)


def test_stale_fallback_timeout_and_recovery(monkeypatch):
    now = int(time.time())
    node = sources.Target("n", HubNode("n", "http://127.0.0.1"), "alias")
    client = Mock()
    client.status.return_value = Mock(error=None, status=dict(sample=reading(now-181)))
    probe = Mock(return_value=dict(demo_samples(now)["Spark"], source="SSH"))
    assert sources.sample(sources.Target("n", node.api), client=client)["stale"]
    result = sources.sample(node, client=client, probe=probe)
    assert result["source"] == "SSH 回退" and "过期" in result["degraded"]
    watch.update("n", result)
    client.status.return_value = Mock(error=Mock(code="TIMEOUT"))
    probe.return_value = dict(error="SSH 超时")
    for _ in range(2):
        watch.update("n", sources.sample(node, client=client, probe=probe))
    assert "offline" in watch.state["nodes"]["n"]["alerts"]
    client.status.return_value = Mock(error=None, status=dict(sample=reading(now), protocol_version=1))
    watch.update("n", sources.sample(node, client=client, probe=probe))
    restored = watch.state["nodes"]["n"]
    assert "error" not in restored and "offline" not in restored["alerts"]
    assert "已解除" in watch.state["events"][0]


@pytest.mark.parametrize("owner,expected", [(True, 0), (False, 2)])
def test_alert_ownership_and_recovery(monkeypatch, owner, expected):
    monkeypatch.setattr(watch, "enabled", lambda: True)
    for i, temperature in enumerate([90, 90, 65, 65]):
        sample = reading(500+i)
        sample["gpus"][0]["temperature_c"] = temperature
        status = dict(sample=sample, notify_enabled=owner, notifier_order_active=["wecom"])
        watch.update("node", sources.normalize(status, 500+i))
    assert len(watch.state["events"]) == 2
    assert len(watch.state["pending"]) == expected
    watch.push.assert_not_called()


def test_runtime_queries_and_silence(tmp_path):
    runtime = MonitorRuntimeService(config(tmp_path))
    query = RuntimeQueryService(runtime)
    for i in range(210):
        runtime._append_event("test", str(i))
    assert len(query.events({"limit": 300})["events"]) == 200
    assert query.history({"limit": 1})["events"][0]["message"] == "209"
    key = "RUNTIME_ERROR_ALERT"
    runtime.notify_enabled = True
    runtime.notification_service.send = Mock(side_effect=AssertionError("suppressed"))
    runtime.silenced_alerts_permanent.add(key)
    runtime.consecutive_failures = 100
    runtime._maybe_send_runtime_error_alert(time.time())
    runtime.acknowledged_alerts.add(key)
    runtime._maybe_send_recovery({}, time.time())
    runtime.notification_service.send.assert_not_called()
    assert key in runtime.silenced_alerts_permanent
    assert key not in runtime.acknowledged_alerts and key not in runtime.state.alert_first_seen_at


def test_stalled_to_unknown_to_completed(tmp_path):
    runtime = MonitorRuntimeService(config(tmp_path))
    data = reading(time.time())
    runtime.collector.collect_sample = Mock(return_value=data)
    for status in ("SUSPECTED_STALLED", "UNKNOWN", "COMPLETED"):
        data["training"]["status"] = status
        runtime._run_cycle()
        assert runtime.state.active_alert == (None if status == "COMPLETED" else "TRAINING_STALLED_ALERT")
    assert runtime.get_snapshot()["protocol_version"] == 1
    assert runtime.last_state_name == "TRAINING_COMPLETED"
    assert b"gpu_monitor_state_code 12.0" in runtime.get_metrics_payload()


def test_legacy_selected_gpu_and_ssh_tasks():
    sample = reading(time.time(), 1)
    sample["gpus"][0]["compute_pids"] = [123]
    status = dict(sample=sample, config_summary={"monitor": {"gpu_ids": [0]}})
    client = Mock()
    client.status.return_value = Mock(error=None, status=status)
    probe = Mock(return_value=dict(boot="boot-1", evaluation="other GPU", tasks=[
        dict(name="another", pids=["456"]), dict(name="ddp", pids=["123", "456"])]))
    target = sources.Target("gpu0", HubNode("gpu0", "http://127.0.0.1"), "gpu0")
    value = sources.sample(target, client=client, probe=probe)
    assert [(t["name"], t["pids"]) for t in value["tasks"]] == [("ddp", ["123"])]
    assert not value["evaluation"]
    sample["gpus"][0]["compute_pids"] = []
    assert not sources.sample(target, client=client, probe=probe)["tasks"]


def test_agent_confirmed_low_usage_immediate_then_recovered(monkeypatch):
    monkeypatch.setattr(watch, "enabled", lambda: True)
    for i in range(12):
        data = reading(i+500)
        data["gpus"][0]["utilization_gpu"] = 1
        status = dict(sample=data, monitor_state="LOW_USAGE_ALERT", notify_enabled=True)
        watch.update("a", sources.normalize(status, i+500))
        assert list(watch.state["nodes"]["a"]["alerts"]) == ["idle"]
    assert len(watch.state["events"]) == 1
    assert not watch.state["pending"]
    watch.update("a", sources.normalize({"sample": reading(512)}, 512))
    assert not watch.state["nodes"]["a"]["alerts"]
    assert len(watch.state["events"]) == 2 and not watch.state["pending"]


def test_controller_keeps_legacy_only_alerts(monkeypatch):
    monkeypatch.setattr(watch, "enabled", lambda: True)
    for stamp in (60, 1260, 1320):
        data = reading(stamp)
        data.update(tasks=[dict(name="run", step=10, pids=["12"])])
        watch.update("a", sources.normalize(dict(sample=data, notify_enabled=True), stamp))
    assert any("日志步数" in s for s in watch.state["pending"])
    for stamp in (1380, 1440):
        data = reading(stamp, 0)
        data.update(tasks=[])
        watch.update("a", sources.normalize(dict(sample=data, notify_enabled=True), stamp))
    assert any("GPU 数据缺失" in s for s in watch.state["pending"])
    assert any("任务进程消失" in s for s in watch.state["pending"])


def test_inventory_change_does_not_replay_old_reports(monkeypatch):
    from controller.__main__ import restore_state
    monkeypatch.setattr(watch, "TARGETS", {"a": sources.Target("a", HubNode("a", "http://127.0.0.1:8090", token="sensitive"))})
    restore_state()
    watch.state["outbox"] = ["first"]
    watch.save()
    assert "sensitive" not in watch.STATE.read_text()
    watch.state.update(outbox=[])
    restore_state()
    assert watch.state["outbox"] == ["first"]
    watch.state.update(outbox=[])
    watch.TARGETS["a"] = sources.Target("a", HubNode("a", "http://127.0.0.1:8091"))
    restore_state()
    assert watch.state["outbox"] == []
    assert len(list(watch.DATA.glob("state-*.json"))) == 1


def test_reports_exclude_stale_node_on_busy_filter(monkeypatch):
    now = int(time.time())
    for name, stamp in (("fresh", now), ("expired", now-200)):
        watch.update(name, demo_samples(stamp)["Studio"])
    monkeypatch.setattr(watch, "HOSTS", ["fresh", "expired"])
    watch.state["updated"] = now
    plan = dict(enabled=True, mode="edge", hosts=watch.HOSTS, cond="busy", at="12:00", every=60, limit=30)
    with serving(ThreadingHTTPServer(("127.0.0.1", 0), watch.Web)) as port:
        monkeypatch.setattr(watch, "ADDR", f"127.0.0.1:{port}")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/preview", json.dumps({"items": [plan]}),
                     {"Origin": "http://"+watch.ADDR, "X-Cluster": "watch"})
        msg = json.load(conn.getresponse())["msg"]
        conn.close()
    scheduled = reports.schedule(plan, watch.snapshot_nodes(watch.state["nodes"], now), now)
    assert msg == "\n\n".join(scheduled) and "fresh" in msg and "expired" not in msg
    watch.push.assert_not_called()


def test_malformed_extra_fields_sanitized_and_mobile_safe():
    now = int(time.time())
    sample = reading(now)
    sample["disks"] = ["bad", {"mount": "/\nfake", "kind": 123, "model": None, "pct": float("inf")}, {"mount": "/data", "kind": "NVMe", "pct": 42.5, "used_gb": 100, "avail_gb": 200, "total_gb": 300}]
    sample["fan_services"] = [None, {"unit": "gpu-fan.service\ninjected", "state": "failed\nbad", "expected": True}]
    sample["queue"] = {"jobs": [None, {"tag": "bad-tag"}], "launcher": True}
    sample["tasks"] = [{"name": "t", "pids": ["1"], "queue_tag": 12345}]
    normalized = sources.normalize({"sample": sample, "protocol_version": 1}, now)
    assert [d["mount"] for d in normalized["disks"]] == ["/ fake", "/data"]
    assert "\n" not in normalized["fan_services"][0]["unit"]
    assert "\n" not in normalized["fan_services"][0]["state"]
    assert normalized["queue"] == {"error": True}
    assert "queue_tag" not in normalized["tasks"][0]
    html = mobile.render({"hosts": ["n1"], "updated": now, "nodes": {"n1": normalized}})
    assert "n1" in html and "/data (NVMe)" in html


def test_manual_off_before_first_poll_and_immediate_reprobe(monkeypatch):
    index_html = (watch.ROOT / "index.html").read_text(encoding="utf-8")
    assert 'class="manual-toggle"' in index_html and 'data-manual-host="' in index_html
    assert 'onclick="toggleManualOff(' not in index_html
    monkeypatch.setattr(watch, "HOSTS", ["cold"])
    monkeypatch.setattr(watch, "DEMO", False)
    watch.force_hosts.clear()
    with serving(ThreadingHTTPServer(("127.0.0.1", 0), watch.Web)) as port:
        monkeypatch.setattr(watch, "ADDR", f"127.0.0.1:{port}")
        headers = {"Origin": "http://" + watch.ADDR, "X-Cluster": "watch"}
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/manual_off", json.dumps({"host": "cold", "off": True}), headers)
        assert json.load(conn.getresponse())["ok"]
        conn.close()
        snap = watch.snapshot_nodes(watch.state["nodes"], int(time.time()))["cold"]
        assert snap["manual_off"] is True and snap["error"] == "人工关机"
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("POST", "/manual_off", json.dumps({"host": "cold", "off": False}), headers)
        assert json.load(conn.getresponse())["ok"]
        conn.close()
        assert watch.state["nodes"]["cold"]["manual_off"] is False
        assert "error" not in watch.state["nodes"]["cold"]
        assert "cold" in watch.force_hosts


def test_restore_state_preserves_plans_manual_off_and_handles_corrupt(monkeypatch):
    from controller.__main__ import _ExclusiveThreadingHTTPServer, restore_state
    assert _ExclusiveThreadingHTTPServer.allow_reuse_address is False
    monkeypatch.setattr(watch, "TARGETS", {
        "a": sources.Target("a", ssh="a"),
        "b": sources.Target("b", ssh="b"),
    })
    watch.state["manual_off"] = {"a": {"at": 1, "reason": "人工关机"}}
    watch.state["plans"] = [{"mode": "daily", "cond": "all", "hosts": ["a", "b"], "at": "09:00", "every": 60, "limit": 85, "enabled": True}]
    watch.state["outbox"] = ["stale-page"]
    watch.state["sources"] = {"a": [None, "a", None], "b": [None, "b", None]}
    watch.save()
    # Rolling upgrade on node b (adding base_url) preserves plans & manual_off while clearing outbox
    watch.TARGETS["b"] = sources.Target("b", HubNode("b", "http://127.0.0.1:18090"), "b")
    watch.state.update(manual_off={}, plans=[], outbox=[])
    restore_state()
    assert watch.state["outbox"] == []
    assert "a" in watch.state["manual_off"]
    assert len(watch.state["plans"]) == 1
    # Corrupt state file does not crash startup
    watch.STATE.write_text("{corrupt-json", encoding="utf-8")
    restore_state()
    assert list(watch.DATA.glob("state-corrupt-*.json"))


def test_collector_emits_host_extras_and_queue_when_linux(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace
    from monitor.collector import GPUCollector
    from monitor.config import MonitorConfig, TrainingProbeConfig

    class Stub(GPUCollector):
        def _run(self, args, timeout_seconds):
            if "--query-gpu=" in args[0]:
                return "0, GPU-0, 80, 1000, 200, 60, 24000, 450, 50\n"
            return "GPU-0, 123\n"
        def query_gpu_inventory(self, timeout_seconds, force_refresh=False):
            return [{"index": 0, "name": "GPU"}]
        def query_process_usage(self, timeout_seconds):
            return {"ok": True, "processes": []}
        def query_system_memory(self):
            return {"ok": True, "used_percent": 40.0}

    fake_proc = tmp_path / "proc"
    (fake_proc / "self").mkdir(parents=True)
    fake_probe = SimpleNamespace(
        collect_tasks=lambda apps, selected_only=False: ([{"name": "driver.py · l0000_s42", "pids": ["123"], "queue_tag": "l0000_s42"}], ""),
        collect_queue=lambda: {"jobs": [{"tag": "l0000_s42", "done": False, "updates": 100000, "validations": 160}], "launcher": True},
        disk_details=lambda: [{"mount": "/", "kind": "NVMe", "pct": 30.0, "used_gb": 100.0, "avail_gb": 200.0, "total_gb": 300.0}],
        fan_services=lambda: [{"unit": "pro4000-fans.service", "state": "active", "expected": True}],
    )
    monkeypatch.setitem(sys.modules, "monitor.task_probe", fake_probe)
    collector = Stub(proc_root=fake_proc)
    sample = collector.collect_sample(MonitorConfig(training=TrainingProbeConfig(collect_tasks=True)))
    assert sample["disks"][0]["mount"] == "/"
    assert sample["fan_services"][0]["unit"] == "pro4000-fans.service"
    assert sample["queue"]["jobs"][0]["tag"] == "l0000_s42"
    normalized = sources.normalize({"sample": sample, "protocol_version": 1}, time.time())
    assert normalized["disks"][0]["mount"] == "/"
    assert normalized["fan_services"][0]["expected"] is True
    assert normalized["queue"]["launcher"] is True
    assert normalized["tasks"][0]["queue_tag"] == "l0000_s42"

