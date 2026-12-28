from pathlib import Path

from monitor.install_plan import InstallPlanner, PreflightChecker


def test_preflight_checker_is_read_only(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("dashboard:\n  auth:\n    enabled: false\n", encoding="utf-8")
    result = PreflightChecker().check(config)

    assert result["ok"] is True
    assert config.exists()


def test_install_plan_serializes_existing_config_warning(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("x", encoding="utf-8")
    plan = InstallPlanner().plan(tmp_path / "target", config)

    assert "existing config" in plan.warnings[0]
    assert plan.to_dict()["config_path"] == str(config)
