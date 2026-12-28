from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from uuid import uuid4

from .backup_manager import BackupManager, BackupSet
from .release_layout import ReleaseSwitcher
from .rollback_manager import RollbackManager


@dataclass(frozen=True)
class UpdatePlan:
    current_version: str
    target_version: str
    backup_paths: tuple[Path, ...]
    verify_steps: tuple[str, ...]
    rollback_target: str


@dataclass(frozen=True)
class UpdateResult:
    ok: bool
    code: str
    message: str
    rollback_available: bool = False


class UpdateManager:
    def __init__(self, health_check: Callable[[], bool], switcher: ReleaseSwitcher | None = None, backup_manager: BackupManager | None = None, rollback_manager: RollbackManager | None = None) -> None:
        self.health_check = health_check
        self.switcher = switcher
        self.backup_manager = backup_manager or BackupManager()
        self.rollback_manager = rollback_manager or RollbackManager()

    def apply(self, plan: UpdatePlan, *, dry_run: bool = True) -> UpdateResult:
        if dry_run:
            return UpdateResult(True, "PLAN_ONLY", "update plan generated", bool(plan.rollback_target))
        backup_set = BackupSet((), ())
        try:
            previous = self.switcher.current() if self.switcher else None
            if self.switcher:
                if not previous or previous != plan.current_version or not self.switcher.layout.release_path(previous).is_dir():
                    return UpdateResult(False, "INVALID_CURRENT", "expected current release unavailable")
                if not self.switcher.layout.release_path(plan.target_version).is_dir():
                    return UpdateResult(False, "INVALID_TARGET", "target release unavailable")
            first_source = next((path for path in plan.backup_paths if path.exists()), None)
            if first_source is not None:
                backup_root = first_source.parent / ".monitor-backup" / uuid4().hex
                backup_set = self.backup_manager.create(plan.backup_paths, backup_root)
            if self.switcher:
                self.switcher.switch(plan.target_version, dry_run=False)
        except (OSError, ValueError):
            return UpdateResult(False, "PREPARE_FAILED", "could not prepare backups or switch release")

        rollback_available = bool(previous or backup_set.paths)
        try:
            healthy = self.health_check()
        except Exception:
            healthy = False
        if healthy:
            if not self.switcher:
                return UpdateResult(False, "NO_TARGET", "no release switcher configured", rollback_available)
            return UpdateResult(True, "UPDATED", "target release verified", rollback_available)

        restored = True
        for original, backup in zip(backup_set.originals, backup_set.paths):
            try:
                result = self.rollback_manager.restore_file(backup, original, dry_run=False)
                restored = result.ok and restored
            except OSError:
                restored = False
        if self.switcher and previous:
            try:
                self.switcher.switch(previous, dry_run=False)
            except (OSError, ValueError):
                restored = False
        if not restored:
            return UpdateResult(False, "ROLLBACK_FAILED", "health check failed and rollback was incomplete", rollback_available)
        return UpdateResult(False, "HEALTH_FAILED", "post-update health check failed", rollback_available)
