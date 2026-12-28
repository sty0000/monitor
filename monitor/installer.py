from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .backup_manager import copy_new_backup
from .install_plan import InstallPlan


@dataclass(frozen=True)
class InstallResult:
    ok: bool
    backup_path: Path | None = None
    message: str = ""


class Installer:
    def apply(self, plan: InstallPlan, *, dry_run: bool = True) -> InstallResult:
        if dry_run:
            return InstallResult(True, message="dry-run: no files written")
        if not plan.config_path.is_file():
            return InstallResult(False, message="config path is not a file")
        backup = plan.config_path.with_suffix(plan.config_path.suffix + ".install.bak")
        try:
            plan.target_dir.mkdir(parents=True, exist_ok=True)
            if backup.exists() or backup.is_symlink():
                if (not backup.is_symlink() and backup.is_file() and not backup.samefile(plan.config_path)
                        and backup.read_bytes() == plan.config_path.read_bytes()):
                    return InstallResult(True, backup_path=backup, message="matching config backup already exists; no deployment performed")
                return InstallResult(False, message="backup path already exists with different content or type")
            copy_new_backup(plan.config_path, backup)
        except OSError:
            return InstallResult(False, message="could not prepare config backup")
        return InstallResult(True, backup_path=backup, message="config backup created; install actions require explicit platform adapter")
