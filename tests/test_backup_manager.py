from pathlib import Path

from monitor.backup_manager import BackupManager


def test_backup_manager_copies_existing_files(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    env = tmp_path / "monitor.env"
    config.write_text("config", encoding="utf-8")
    env.write_text("env", encoding="utf-8")
    backup = BackupManager().create((config, env, tmp_path / "missing"), tmp_path / "backup")

    assert len(backup.paths) == 2
    assert (tmp_path / "backup" / "config.yaml").read_text(encoding="utf-8") == "config"
    assert (tmp_path / "backup" / "monitor.env").read_text(encoding="utf-8") == "env"
