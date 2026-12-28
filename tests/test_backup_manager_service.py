from pathlib import Path

from monitor.backup_manager import BackupManager


def test_backup_manager_preserves_config_env_and_service(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    env = tmp_path / "gpu-monitor.env"
    service = tmp_path / "gpu-monitor.service"
    config.write_text("config", encoding="utf-8")
    env.write_text("env", encoding="utf-8")
    service.write_text("service", encoding="utf-8")

    backup = BackupManager().create((config, env, service), tmp_path / "backup")

    assert {path.name for path in backup.paths} == {"config.yaml", "gpu-monitor.env", "gpu-monitor.service"}
    assert (tmp_path / "backup" / "gpu-monitor.service").read_text(encoding="utf-8") == "service"
