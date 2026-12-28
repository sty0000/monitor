import json
from pathlib import Path

from monitor import commands_cli
from monitor.commands_cli import EXIT_ARGUMENT_OR_CONFIG, EXIT_AUTH_FAILURE, EXIT_NODE_UNREACHABLE, EXIT_TIMEOUT, exit_code



def _config(path: Path) -> None:
    path.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")


def test_legacy_entrypoint_help_smoke() -> None:
    assert commands_cli.exit_code({"ok": True}) == 0
    assert exit_code({"ok": False, "code": "INVALID_COMMAND"}) == EXIT_ARGUMENT_OR_CONFIG
    assert exit_code({"ok": False, "code": "UNAUTHORIZED"}) == EXIT_AUTH_FAILURE
    assert exit_code({"ok": False, "code": "UNREACHABLE"}) == EXIT_NODE_UNREACHABLE
    assert exit_code({"ok": False, "code": "TIMEOUT"}) == EXIT_TIMEOUT

def test_cli_status_json(tmp_path: Path, capsys) -> None:
    config = tmp_path / "config.yaml"
    _config(config)

    assert commands_cli.main(["--config", str(config), "--json", "status"]) == 0
    assert '"monitor_state": "INIT"' in capsys.readouterr().out


def test_cli_notify_disable(tmp_path: Path, capsys) -> None:
    config = tmp_path / "config.yaml"
    _config(config)

    assert commands_cli.main(["--config", str(config), "--json", "notify", "disable"]) == 0
    assert '"ok": true' in capsys.readouterr().out


def test_cli_install_apply_is_dry_run_without_apply_flag(tmp_path: Path, capsys) -> None:
    config = tmp_path / "config.yaml"
    _config(config)

    assert commands_cli.main(["--config", str(config), "--json", "install", "apply"]) == 0
    assert '"PLAN_ONLY"' in capsys.readouterr().out
    assert not config.with_suffix(".yaml.install.bak").exists()


    config = tmp_path / "config.yaml"
    _config(config)
    assert commands_cli.main(["--config", str(config), "--json", "install", "check"]) == 0
    assert '"PREFLIGHT"' in capsys.readouterr().out
    assert commands_cli.main(["--config", str(config), "--json", "update", "check"]) == 0
    assert '"PLAN_ONLY"' in capsys.readouterr().out

def test_cli_node_list(tmp_path: Path, capsys) -> None:
    config = tmp_path / "config.yaml"
    nodes = tmp_path / "nodes.yaml"
    _config(config)
    nodes.write_text("nodes:\n  - name: gpu-a\n    base_url: http://127.0.0.1:8090\n", encoding="utf-8")

    assert commands_cli.main(["--config", str(config), "--json", "node", "list", "--nodes", str(nodes)]) == 0
    assert '"gpu-a"' in capsys.readouterr().out


def test_cli_node_status_requires_target(tmp_path: Path, capsys) -> None:
    config = tmp_path / "config.yaml"
    nodes = tmp_path / "nodes.yaml"
    _config(config)
    nodes.write_text("nodes: []\n", encoding="utf-8")

    assert commands_cli.main(["--config", str(config), "--json", "node", "status", "--nodes", str(nodes)]) == 2
    assert '"INVALID_ARGUMENT"' in capsys.readouterr().out

def test_cli_config_validate_and_events(tmp_path: Path, capsys) -> None:
    config = tmp_path / "config.yaml"
    _config(config)

    assert commands_cli.main(["--config", str(config), "--json", "config", "validate"]) == 0
    assert '"configuration valid"' in capsys.readouterr().out
    assert commands_cli.main(["--config", str(config), "--json", "events"]) == 0
    assert '"events"' in capsys.readouterr().out

def test_cli_alert_rejects_invalid_mode(tmp_path: Path, capsys) -> None:
    config = tmp_path / "config.yaml"
    _config(config)

    assert commands_cli.main(["--config", str(config), "--json", "alert", "silence", "--mode", "bad"]) == 1
    assert '"ok": false' in capsys.readouterr().out


def test_offline_commands_skip_runtime_and_report_backup_only(tmp_path: Path, monkeypatch, capsys) -> None:
    def forbidden(_config):
        raise AssertionError("this operation must not initialize the agent")

    monkeypatch.setattr(commands_cli, "load_runtime", forbidden)
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "missing.yaml"
    argv = ["--config", str(config), "--json"]
    nodes = tmp_path / "nodes.yaml"
    nodes.write_text("nodes: []", encoding="utf-8")
    assert commands_cli.main([*argv, "node", "list", "--nodes", str(nodes)]) == 0
    assert json.loads(capsys.readouterr().out)["nodes"] == []
    assert commands_cli.main([*argv, "update", "check"]) == 0
    assert not json.loads(capsys.readouterr().out)["data"]["rollback_available"]
    assert commands_cli.main([*argv, "install", "check"]) == commands_cli.EXIT_INSTALL_OR_UPDATE
    assert not json.loads(capsys.readouterr().out)["ok"]
    config.write_text("dashboard: [invalid-test-value", encoding="utf-8")
    assert commands_cli.main([*argv, "install", "apply", "--apply"]) == commands_cli.EXIT_INSTALL_OR_UPDATE
    assert "invalid-test-value" not in capsys.readouterr().out
    assert not config.with_suffix(".yaml.install.bak").exists()
    _config(config)
    for _ in range(2):
        assert commands_cli.main([*argv, "install", "apply", "--apply"]) == 0
        assert json.loads(capsys.readouterr().out)["code"] == "CONFIG_BACKUP_READY"
    assert config.with_suffix(".yaml.install.bak").read_bytes() == config.read_bytes()
