from pathlib import Path

from monitor.migration_service import MigrationService


def test_migration_service_dry_run_is_read_only(tmp_path: Path) -> None:
    old = tmp_path / "old.yaml"
    example = tmp_path / "example.yaml"
    old.write_text("old", encoding="utf-8")
    example.write_text("example", encoding="utf-8")
    calls = []

    def fake_migrate(old_path, example_path, dry_run):
        calls.append((old_path, example_path, dry_run))
        return "diff"

    result = MigrationService(fake_migrate).dry_run(old, example)

    assert result.ok is True
    assert result.preview == "schema 1->1\ndiff"
    assert calls == [(old, example, True)]
    assert old.read_text(encoding="utf-8") == "old"


def test_default_migration_service_uses_real_redacted_preview(tmp_path: Path) -> None:
    old = tmp_path / "old.yaml"
    example = tmp_path / "example.yaml"
    old.write_text("schema_version: 2\ndashboard: {auth: {token: simulated-private}}", encoding="utf-8")
    example.write_text("dashboard: {auth: {token: CHANGE_ME}, port: 9095}", encoding="utf-8")
    result = MigrationService().dry_run(old, example)
    assert result.ok and result.preview.startswith("schema 2->2\n")
    assert "dashboard.port" in result.preview
    assert "simulated-private" not in result.preview
    assert sorted(tmp_path.iterdir()) == [example, old]
