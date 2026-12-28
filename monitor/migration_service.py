from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config_migrate import build_migration_plan, render_migration_preview


@dataclass(frozen=True)
class MigrationResult:
    ok: bool
    preview: str
    backup_path: Path | None = None
    rolled_back: bool = False
    message: str = ""


class MigrationService:
    def __init__(self, migrate_function: Callable[..., str] | None = None) -> None:
        self.migrate_function = migrate_function

    def dry_run(self, old_path: Path, example_path: Path, from_version: int = 1, to_version: int = 1) -> MigrationResult:
        if self.migrate_function is None:
            plan = build_migration_plan(example_path, old_path)
            preview = render_migration_preview(plan)
            from_version = plan.old_config["schema_version"]
            to_version = plan.merged_config["schema_version"]
        else:
            preview = self.migrate_function(old_path, example_path, dry_run=True)
        return MigrationResult(True, f"schema {from_version}->{to_version}\n{preview}", message="migration preview completed")
