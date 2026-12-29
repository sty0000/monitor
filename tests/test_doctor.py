from __future__ import annotations

from functools import partial
from pathlib import Path

import pytest

from monitor.doctor import DoctorCheck, check_dcgm_service, check_history_file, check_systemd_runtime, check_systemd_service_file, render_checks, run_doctor


def _write_config(path: Path, port: int = 8090) -> None:
    path.write_text(
        f'''
monitor:
  instance_name: test-host
dashboard:
  host: 127.0.0.1
  port: {port}
  auth:
    enabled: true
    token: config-token
platform:
  profile: auto
  telemetry_order: [dcgm, nvidia_smi]
history:
  enabled: false
''',
        encoding="utf-8",
    )


def test_render_checks_includes_hints_and_summary() -> None:
    text = render_checks([
        DoctorCheck("config", "ok", "loaded"),
        DoctorCheck("dcgmi", "warn", "not found", "fallback to nvidia-smi"),
        DoctorCheck("deps", "error", "missing", "pip install -r requirements.txt"),
    ])

    assert "[OK] config: loaded" in text
    assert "[WARN] dcgmi: not found" in text
    assert "hint: fallback to nvidia-smi" in text
    assert "summary: errors=1 warnings=1" in text


@pytest.fixture
def local_doctor(tmp_path: Path, monkeypatch):
    """Keep host unit files, systemctl, GPUs and listening ports out of these tests."""
    monkeypatch.setattr("monitor.doctor.shutil.which", lambda name: None)
    monkeypatch.setattr("monitor.doctor.GPUCollector.detect_platform", lambda *args, **kwargs: {})
    monkeypatch.setattr("monitor.doctor._port_is_open", lambda host, port: False)
    return partial(
        run_doctor,
        service_file=tmp_path / "missing.service",
        skip_systemd_checks=True,
        skip_network_checks=True,
    )


def test_run_doctor_reports_missing_config(tmp_path: Path, local_doctor) -> None:
    checks = local_doctor(
        config_path=tmp_path / "missing.yaml",
        env_path=tmp_path / "missing.env",
    )

    by_name = {check.name: check for check in checks}
    assert by_name["config"].status == "warn"
    assert by_name["env_file"].status == "warn"


def test_run_doctor_loads_config_and_env_without_network(tmp_path: Path, local_doctor) -> None:
    config_path = tmp_path / "config.yaml"
    env_path = tmp_path / "gpu-monitor.env"
    _write_config(config_path)
    env_path.write_text("GPU_MONITOR_DASHBOARD_AUTH_TOKEN=env-token\n", encoding="utf-8")

    checks = local_doctor(config_path=config_path, env_path=env_path)

    by_name = {check.name: check for check in checks}
    assert by_name["config"].status == "ok"
    assert by_name["env_file"].status == "ok"
    assert "api_health" not in by_name


def test_check_systemd_service_file_detects_common_exec_risks(tmp_path: Path, monkeypatch) -> None:
    # Keep /home/ for ProtectHome semantics, without probing the runner's home.
    real_stat = Path.stat

    def missing_paths(path, *args, **kwargs):
        if path in (Path("/home/ubuntu/monitor"), Path("/missing/python")):
            raise FileNotFoundError(2, "fixture path not found")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", missing_paths)
    service = tmp_path / "gpu-monitor-dashboard.service"
    env_file = tmp_path / "gpu-monitor.env"
    config_path = tmp_path / "missing-config.yaml"
    service.write_text(
        "\n".join([
            "[Service]",
            "WorkingDirectory=/home/ubuntu/monitor",
            f"ExecStart=/missing/python -m monitor.dashboard --config {config_path}",
            f"EnvironmentFile={env_file}",
            "ProtectHome=true",
            "User=ubuntu",
            "Group=ubuntu",
            "",
        ]),
        encoding="utf-8",
    )

    checks = check_systemd_service_file(service, env_file)
    by_name = {check.name: check for check in checks}

    assert by_name["systemd_service_file"].status == "ok"
    assert by_name["service_working_directory"].status == "warn"
    assert by_name["service_execstart_python"].status == "warn"
    assert by_name["service_execstart_config"].status == "warn"
    assert by_name["service_environment_file"].status == "warn"
    assert by_name["service_path"].status == "warn"
    assert by_name["protect_home"].status == "warn"


def test_check_systemd_service_file_handles_permission_error(tmp_path: Path, monkeypatch) -> None:
    service = tmp_path / "gpu-monitor-dashboard.service"
    env_file = tmp_path / "gpu-monitor.env"
    service.write_text(
        "[Service]\nWorkingDirectory=/home/ubuntu/monitor\nExecStart=/home/ubuntu/py -m monitor.dashboard --config /home/ubuntu/config.yaml\n",
        encoding="utf-8",
    )
    real_exists = Path.exists

    def guarded_exists(self: Path) -> bool:
        if str(self).replace("\\", "/").startswith("/home/ubuntu"):
            raise PermissionError("Permission denied")
        return real_exists(self)

    monkeypatch.setattr(Path, "exists", guarded_exists)
    checks = check_systemd_service_file(service, env_file)
    by_name = {check.name: check for check in checks}
    assert by_name["service_working_directory"].status == "warn"
    assert by_name["service_execstart_python"].status == "warn"
    assert by_name["service_execstart_config"].status == "warn"


def _deny_file_read(monkeypatch, blocked: Path) -> None:
    # Metadata is accessible, but the contents are not, even when running as root.
    real_open = Path.open

    def deny_read(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("private-error-detail")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_read)


@pytest.mark.parametrize("denied", ["service", "env"])
def test_doctor_handles_unreadable_systemd_files(tmp_path: Path, monkeypatch, local_doctor, denied) -> None:
    service = tmp_path / "test.service"
    env = tmp_path / "test.env"
    service.write_text(f"[Service]\nEnvironmentFile={env}\nUser=unit-user\n", encoding="utf-8")
    env.write_text("GPU_MONITOR_DASHBOARD_AUTH_TOKEN=fixture-only\n", encoding="utf-8")
    _deny_file_read(monkeypatch, service if denied == "service" else env)
    checks = local_doctor(config_path=tmp_path / "missing.yaml", env_path=env, service_file=service)
    by_name = {check.name: check for check in checks}
    assert by_name["platform"].status == "ok"
    assert "fixture-only" not in render_checks(checks)
    assert "private-error-detail" not in render_checks(checks)
    if denied == "service":
        assert by_name["systemd_service_file"].status == "warn"
        assert "service_execstart" not in by_name
        assert by_name["env_file"].status == "ok"
    else:
        assert by_name["systemd_service_file"].status == "ok"
        assert by_name["env_file"].status == "warn"
        assert by_name["service_environment_file"].status == "warn"
        assert by_name["service_user"].status == "ok"


def test_check_systemd_runtime_skips_comparison_when_unit_unreadable(tmp_path: Path, monkeypatch) -> None:
    service = tmp_path / "test.service"
    service.write_text("User=test\n", encoding="utf-8")
    monkeypatch.setattr("monitor.doctor._run_command", lambda *a, **kw: (True, "User=test\nMainPID=123"))
    _deny_file_read(monkeypatch, service)
    by_name = {c.name: c for c in check_systemd_runtime("test", service)}
    assert by_name["systemd_show"].status == "ok"
    assert by_name["service_runtime_comparison"].status == "warn"
    assert "service_runtime_user" not in by_name


def test_run_doctor_accepts_service_file_override(tmp_path: Path, local_doctor) -> None:
    import sys

    config_path = tmp_path / "config.yaml"
    env_path = tmp_path / "gpu-monitor.env"
    service_path = tmp_path / "service.service"
    _write_config(config_path)
    env_path.write_text("GPU_MONITOR_DASHBOARD_AUTH_TOKEN=env-token\n", encoding="utf-8")
    service_path.write_text(
        "\n".join([
            "[Service]",
            f"WorkingDirectory={tmp_path}",
            f"ExecStart={sys.executable} -m monitor.dashboard --config {config_path}",
            "Environment=PATH=/usr/local/bin:/usr/bin:/bin",
            f"EnvironmentFile={env_path}",
            "ProtectHome=false",
            "ProtectSystem=full",
            "User=test",
            "Group=test",
            "",
        ]),
        encoding="utf-8",
    )

    checks = local_doctor(config_path=config_path, env_path=env_path, service_file=service_path)
    by_name = {check.name: check for check in checks}

    assert by_name["systemd_service_file"].status == "ok"
    assert by_name["service_execstart"].status == "ok"
    assert by_name["service_environment_file"].status == "ok"


def test_check_systemd_runtime_reports_show_values(monkeypatch, tmp_path: Path) -> None:
    service = tmp_path / "svc.service"
    service.write_text("WorkingDirectory=/tmp\nUser=a\nGroup=b\n", encoding="utf-8")

    def fake_run(command, timeout_seconds=5):
        if command[:2] == ["systemctl", "is-active"]:
            return True, "active"
        if command[:2] == ["systemctl", "show"]:
            return True, "MainPID=123\nExecMainStatus=0\nResult=success\nFragmentPath=" + str(service) + "\nWorkingDirectory=/tmp\nUser=a\nGroup=b\n"
        return False, "bad"

    monkeypatch.setattr("monitor.doctor._run_command", fake_run)
    checks = check_systemd_runtime("gpu-monitor-dashboard", service)
    by_name = {check.name: check for check in checks}

    assert by_name["systemd_active"].status == "ok"
    assert by_name["systemd_show"].status == "ok"
    assert by_name["service_runtime_user"].status == "ok"


def test_check_dcgm_service_accepts_nvidia_dcgm(monkeypatch) -> None:
    def fake_run(command, timeout_seconds=5):
        return (True, "active") if command[-1] == "nvidia-dcgm" else (False, "inactive")

    monkeypatch.setattr("monitor.doctor._run_command", fake_run)
    checks = check_dcgm_service()

    assert checks[0].name == "dcgm_service"
    assert checks[0].status == "ok"


def test_check_history_file_reports_bad_lines(tmp_path: Path) -> None:
    history_path = tmp_path / "history.jsonl"
    history_path.write_text('{"ok": true}\nnot-json\n', encoding="utf-8")
    config = type("Config", (), {"history": type("History", (), {"enabled": True, "path": str(history_path)})()})()

    checks = check_history_file(config)
    by_name = {check.name: check for check in checks}

    assert by_name["history_file"].status == "warn"
    assert "bad_lines=1" in by_name["history_file"].message


@pytest.fixture
def file_doctor(local_doctor, monkeypatch):
    monkeypatch.setattr("monitor.config._env_text", lambda name, default: default)
    monkeypatch.setattr("monitor.config._env_bool", lambda name, default: default)
    return local_doctor


def _check_safe_report(checks):
    import json
    from dataclasses import asdict

    serialized = json.dumps([asdict(check) for check in checks], ensure_ascii=False)
    assert "private-error-detail" not in serialized
    assert "private-error-detail" not in render_checks(checks)
    return {check.name: check for check in checks}


@pytest.mark.parametrize("failure", ["missing", "permission", "yaml", "field", "encoding"])
def test_doctor_config_failures_are_safe_and_nonfatal(tmp_path, monkeypatch, file_doctor, failure):
    path = tmp_path / "config.yaml"
    if failure == "permission":
        _write_config(path)
        _deny_file_read(monkeypatch, path)
    elif failure == "yaml":
        path.write_text("dashboard: [private-error-detail, }", encoding="utf-8")
    elif failure == "field":
        path.write_text("dashboard:\n  port: private-error-detail\n", encoding="utf-8")
    elif failure == "encoding":
        path.write_bytes(b"private-error-detail\xff")

    checks = file_doctor(config_path=path, env_path=tmp_path / "test.env")
    results = _check_safe_report(checks)
    assert results["config"].status == ("warn" if failure == "missing" else "error")
    assert results["config"].hint
    assert results["platform"].status == "ok"
    assert "env_file" in results


def test_doctor_loads_config_without_metadata_access(tmp_path, monkeypatch, file_doctor):
    config = tmp_path / "config.yaml"
    _write_config(config)
    real_stat = Path.stat

    def deny_config_stat(path, *args, **kwargs):
        if path == config:
            raise PermissionError("private-error-detail")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", deny_config_stat)
    checks = file_doctor(config_path=config, env_path=tmp_path / "test.env")
    assert _check_safe_report(checks)["config"].status == "ok"


@pytest.mark.parametrize("failure,warning", [
    ("missing_directory", "history_directory"),
    ("directory_stat", "history_directory"),
    ("access", "history_directory_writable"),
    ("missing_file", "history_file"),
    ("permission", "history_file"),
    ("encoding", "history_file"),
    ("rotated", "history_file"),
    ("replaced", "history_file"),
    ("file_stat", "history_file"),
])
def test_doctor_history_failures_preserve_later_checks(tmp_path, monkeypatch, file_doctor, failure, warning):
    import json
    import os

    config = tmp_path / "config.yaml"
    history = tmp_path / "logs" / "history.jsonl"
    config.write_text(
        "dashboard:\n  auth:\n    token: private-error-detail\n"
        f"history:\n  enabled: true\n  path: {json.dumps(str(history))}\n",
        encoding="utf-8",
    )
    if failure != "missing_directory":
        history.parent.mkdir()
        if failure != "missing_file":
            history.write_bytes(b"\xff" if failure == "encoding" else b'{"ok": true}\n')
    if failure == "permission":
        _deny_file_read(monkeypatch, history)

    real_stat = Path.stat
    real_access = os.access
    file_stats = []

    def check_stat(path, *args, **kwargs):
        if path == history.parent and failure == "directory_stat":
            raise PermissionError("private-error-detail")
        if path == history:
            file_stats.append(path)
            if failure == "file_stat":
                raise PermissionError("private-error-detail")
            if failure == "rotated":
                raise FileNotFoundError("private-error-detail")
            if failure == "replaced":
                return real_stat(config, *args, **kwargs)
        return real_stat(path, *args, **kwargs)

    def check_access(path, *args, **kwargs):
        if path == history.parent and failure == "access":
            raise PermissionError("private-error-detail")
        return real_access(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", check_stat)
    monkeypatch.setattr(os, "access", check_access)
    checks = file_doctor(config_path=config, env_path=tmp_path / "test.env")
    results = _check_safe_report(checks)
    assert results["config"].status == "ok"
    assert results[warning].status == "warn"
    assert results[warning].hint
    assert "dashboard_port" in results
    if failure in {"directory_stat", "access"}:
        assert results["history_file"].status == "ok"
        assert results["history_file_mtime"].status == "ok"
        assert file_stats == [history]
    else:
        assert results["history_file"].status == "warn"
        assert "history_file_mtime" not in results
