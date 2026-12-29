from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path

import pytest

from monitor import doctor


MARKER = "private-test-marker"


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("command,expected", [
    (f"/opt/{MARKER}/python -m monitor.dashboard --config /opt/{MARKER}/config.yaml --token {MARKER}", "ok"),
    (f"/usr/bin/env KEY={MARKER} python -m monitor.dashboard --config={MARKER}", "ok"),
    (f"python -m monitor.dashboard.other --password {MARKER}", "warn"),
    (f'python -m monitor.dashboard --config "{MARKER}', "warn"),
])
def test_doctor_does_not_echo_service_arguments(tmp_path: Path, monkeypatch, capsys, as_json, command, expected):
    service = tmp_path / "test.service"
    service.write_text(
        f"[Service]\nExecStart={command}\nEnvironment=PATH=/usr/local/bin:/usr/bin TOKEN={MARKER}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor.shutil, "which", lambda _: None)
    monkeypatch.setattr(doctor.GPUCollector, "detect_platform", lambda *a, **kw: {})
    args = ["--service-file", str(service), "--config", str(tmp_path / "missing.yaml"),
            "--env", str(tmp_path / "missing.env"), "--skip-network-checks", "--skip-systemd-checks"]
    with pytest.warns(DeprecationWarning):
        doctor.main(args + (["--json"] if as_json else []))
    output = capsys.readouterr()
    assert MARKER not in output.err + output.out
    if as_json:
        checks = {row["name"]: row for row in json.loads(output.out)}
        assert checks["service_execstart"]["status"] == expected
        if expected == "ok":
            assert "service_execstart_python" in checks
            assert checks["service_execstart_config"]["status"] == "warn"
    else:
        assert f"[{expected.upper()}] service_execstart" in output.out


def test_quoted_execstart_checks_paths_without_disclosing_them(tmp_path: Path):
    paths = [tmp_path / f"{MARKER} {name}" for name in ("python", "config")]
    for path in paths:
        path.touch()
    service = tmp_path / "unit"
    service.write_text(f'ExecStart="{paths[0]}" -m monitor.dashboard --config "{paths[1]}"\n', encoding="utf-8")
    rows = doctor.check_systemd_service_file(service, tmp_path / "missing.env")
    assert MARKER not in doctor.render_checks(rows)
    checks = {row.name: row.status for row in rows}
    assert checks["service_execstart_python"] == checks["service_execstart_config"] == "ok"


def test_failed_systemctl_show_cannot_echo_execstart(monkeypatch, tmp_path: Path):
    def run(args, **kwargs):
        if args[1] == "is-active":
            return True, "active"
        return False, f"ExecStart=/usr/bin/python --token {MARKER}"

    monkeypatch.setattr(doctor, "_run_command", run)
    rows = doctor.check_systemd_runtime("monitor", tmp_path / "unit")
    assert MARKER not in doctor.render_checks(rows)
    assert rows[-1].status == "warn"


@pytest.mark.parametrize("check", [doctor._http_json, doctor._http_status])
def test_http_error_does_not_echo_received_body(check, monkeypatch):
    def deny(*args, **kwargs):
        raise urllib.error.HTTPError("http://localhost", 401, "denied", {}, io.BytesIO(MARKER.encode()))

    monkeypatch.setattr(doctor.urllib.request, "urlopen", deny)
    result = check("http://localhost", token=MARKER)
    assert not result[0] and result[1] == "HTTP 401"
