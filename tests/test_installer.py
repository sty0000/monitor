from pathlib import Path

from monitor.install_plan import InstallPlanner
from monitor.installer import Installer


def test_installer_apply_is_idempotent_after_backup_exists(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("config", encoding="utf-8")
    plan = InstallPlanner().plan(tmp_path / "target", config)
    installer = Installer()

    assert installer.apply(plan, dry_run=False).ok is True
    second = installer.apply(plan, dry_run=False)

    assert second.ok is True
    assert second.backup_path == config.with_suffix(".yaml.install.bak")
    assert config.read_text(encoding="utf-8") == "config"

    config.write_text("edited", encoding="utf-8")
    conflict = installer.apply(plan, dry_run=False)
    assert not conflict.ok
    assert "backup path already exists" in conflict.message
    assert second.backup_path.read_text(encoding="utf-8") == "config"
    assert config.read_text(encoding="utf-8") == "edited"


def test_installer_dry_run_writes_nothing(tmp_path: Path) -> None:
    config = tmp_path / "dry-config.yaml"
    config.write_text("config", encoding="utf-8")
    plan = InstallPlanner().plan(tmp_path / "dry-target", config)

    result = Installer().apply(plan, dry_run=True)

    assert result.ok is True
    assert not config.with_suffix(".yaml.install.bak").exists()


def test_installer_creates_backup_only_when_explicit(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("config", encoding="utf-8")
    plan = InstallPlanner().plan(tmp_path / "target", config)

    result = Installer().apply(plan, dry_run=False)

    assert result.ok is True
    assert result.backup_path is not None
    assert result.backup_path.read_text(encoding="utf-8") == "config"
