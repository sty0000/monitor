from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class RollbackResult:
    ok: bool
    message: str
    restored_path: Path | None = None


class RollbackManager:
    def restore_file(self, backup_path: Path, target_path: Path, *, dry_run: bool = True) -> RollbackResult:
        if not backup_path.is_file() or backup_path.is_symlink():
            return RollbackResult(False, "backup must be a regular file")
        if target_path.is_symlink() or (target_path.exists() and not target_path.is_file()):
            return RollbackResult(False, "rollback target must be a regular file")
        if dry_run:
            return RollbackResult(True, "dry-run: rollback not applied", target_path)
        try:
            with NamedTemporaryFile(dir=target_path.parent, prefix=f".{target_path.name}.restore-",
                                    suffix=".tmp", delete=False) as file:
                staged = Path(file.name)
            shutil.copy2(backup_path, staged)
            staged.replace(target_path)
        except OSError:
            return RollbackResult(False, "rollback could not replace the target file")
        return RollbackResult(True, "rollback restored backup", target_path)
