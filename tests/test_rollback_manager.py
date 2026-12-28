from pathlib import Path

from monitor.rollback_manager import RollbackManager


def test_rollback_manager_dry_run_and_restore(tmp_path: Path) -> None:
    backup = tmp_path / "config.bak"
    target = tmp_path / "config.yaml"
    backup.write_text("previous", encoding="utf-8")
    target.write_text("current", encoding="utf-8")
    manager = RollbackManager()

    assert manager.restore_file(backup, target, dry_run=True).ok is True
    assert target.read_text(encoding="utf-8") == "current"
    assert manager.restore_file(backup, target, dry_run=False).ok is True
    assert target.read_text(encoding="utf-8") == "previous"
