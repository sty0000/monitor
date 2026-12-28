from pathlib import Path

from monitor.backup_manager import BackupManager
from monitor.release_layout import ReleaseLayout, ReleaseSwitcher
from monitor.rollback_manager import RollbackManager
from monitor.update_manager import UpdateManager, UpdatePlan


def test_update_manager_checks_health_on_target_release(tmp_path: Path) -> None:
    layout = ReleaseLayout(tmp_path / "releases-root")
    layout.release_path("0.1").mkdir(parents=True)
    layout.release_path("0.2").mkdir(parents=True)
    switcher = ReleaseSwitcher(layout)
    switcher.switch("0.1", dry_run=False)
    plan = UpdatePlan("0.1", "0.2", (), ("health",), "0.1")

    result = UpdateManager(lambda: switcher.current() == "0.2", switcher=switcher).apply(plan, dry_run=False)

    assert result.code == "UPDATED"
    assert switcher.current() == "0.2"

def test_update_manager_restores_previous_release_on_health_failure(tmp_path: Path) -> None:
    layout = ReleaseLayout(tmp_path / "failure-releases-root")
    layout.release_path("0.1").mkdir(parents=True)
    layout.release_path("0.2").mkdir(parents=True)
    switcher = ReleaseSwitcher(layout)
    switcher.switch("0.1", dry_run=False)
    plan = UpdatePlan("0.1", "0.2", (), ("health",), "0.1")

    result = UpdateManager(lambda: False, switcher=switcher).apply(plan, dry_run=False)

    assert result.code == "HEALTH_FAILED"
    assert switcher.current() == "0.1"


def test_update_manager_restores_config_backup_on_health_failure(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("old", encoding="utf-8")
    plan = UpdatePlan("0.1", "0.2", (config,), ("health",), "0.1")

    def failed_health():
        config.write_text("new", encoding="utf-8")
        return False

    result = UpdateManager(failed_health, backup_manager=BackupManager(), rollback_manager=RollbackManager()).apply(plan, dry_run=False)

    assert result.code == "HEALTH_FAILED"
    assert config.read_text(encoding="utf-8") == "old"


def test_update_manager_backs_up_before_health_check(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("config", encoding="utf-8")
    plan = UpdatePlan("0.1", "0.2", (config,), ("health",), "0.1")

    result = UpdateManager(lambda: False, backup_manager=BackupManager()).apply(plan, dry_run=False)

    assert result.code == "HEALTH_FAILED"
    snapshots = list((tmp_path / ".monitor-backup").glob("*/config.yaml"))
    assert len(snapshots) == 1
    assert snapshots[0].read_text(encoding="utf-8") == "config"


def test_update_manager_plan_does_not_apply() -> None:
    plan = UpdatePlan("0.1", "0.2", (Path("backup"),), ("health",), "0.1")
    result = UpdateManager(lambda: False).apply(plan, dry_run=True)

    assert result.ok is True
    assert result.code == "PLAN_ONLY"
    assert result.rollback_available is True


def test_update_manager_rejects_failed_health() -> None:
    plan = UpdatePlan("0.1", "0.2", (), ("health",), "0.1")
    result = UpdateManager(lambda: False).apply(plan, dry_run=False)

    assert result.ok is False
    assert result.code == "HEALTH_FAILED"


def test_failed_update_restores_matching_files_and_retains_backups(tmp_path: Path) -> None:
    layout = ReleaseLayout(tmp_path)
    switcher = ReleaseSwitcher(layout)
    for version in ("0.1", "0.2"):
        layout.release_path(version).mkdir(parents=True)
    switcher.switch("0.1", dry_run=False)
    optional = tmp_path / "missing.env"
    config = tmp_path / "config.yaml"
    env = tmp_path / "service.env"
    env.write_text("old env", encoding="utf-8")
    plan = UpdatePlan("0.1", "0.2", (optional, config, env), ("health",), "0.1")
    checked = []

    def crash() -> bool:
        checked.append(switcher.current())
        config.write_text("changed config", encoding="utf-8")
        env.write_text("changed env", encoding="utf-8")
        raise TimeoutError("health timeout")

    manager = UpdateManager(crash, switcher=switcher)
    for content in ("first config", "second config"):
        config.write_text(content, encoding="utf-8")
        result = manager.apply(plan, dry_run=False)
        assert result.code == "HEALTH_FAILED"
        assert switcher.current() == "0.1"
        assert not optional.exists()
        assert config.read_text(encoding="utf-8") == content
        assert env.read_text(encoding="utf-8") == "old env"
    assert checked == ["0.2", "0.2"]
    backups = (tmp_path / ".monitor-backup").glob("*/config.yaml")
    assert sorted(p.read_text(encoding="utf-8") for p in backups) == ["first config", "second config"]


def test_update_manager_refuses_stale_or_missing_release(tmp_path: Path) -> None:
    layout = ReleaseLayout(tmp_path)
    layout.release_path("0.1").mkdir(parents=True)
    switcher = ReleaseSwitcher(layout)
    switcher.switch("0.1", dry_run=False)
    manager = UpdateManager(lambda: True, switcher=switcher)
    for current, target, expected in [
        ("0.0", "0.1", "INVALID_CURRENT"),
        ("0.1", "0.2", "INVALID_TARGET"),
        ("0.1", "..", "PREPARE_FAILED"),
    ]:
        plan = UpdatePlan(current, target, (), ("health",), current)
        assert manager.apply(plan, dry_run=False).code == expected
        assert switcher.current() == "0.1"


def test_partial_file_rollback_still_switches_back(tmp_path: Path, monkeypatch) -> None:
    layout = ReleaseLayout(tmp_path)
    for version in ("0.1", "0.2"):
        layout.release_path(version).mkdir(parents=True)
    switcher = ReleaseSwitcher(layout)
    switcher.switch("0.1", dry_run=False)
    config = tmp_path / "config.yaml"
    config.write_text("backup", encoding="utf-8")
    plan = UpdatePlan("0.1", "0.2", (config,), ("health",), "0.1")
    manager = UpdateManager(lambda: False, switcher=switcher)

    def denied(*args, **kwargs):
        raise PermissionError("read-only target")

    monkeypatch.setattr(manager.rollback_manager, "restore_file", denied)
    assert manager.apply(plan, dry_run=False).code == "ROLLBACK_FAILED"
    assert switcher.current() == "0.1"
