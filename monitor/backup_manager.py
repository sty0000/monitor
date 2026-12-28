from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path


def copy_new_backup(source: Path, target: Path) -> None:
    """Reserve a private file first. Never truncate a prior recovery copy."""
    descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    shutil.copy2(source, target)


@dataclass(frozen=True)
class BackupSet:
    paths: tuple[Path, ...]
    originals: tuple[Path, ...]


class BackupManager:
    def create(self, paths: tuple[Path, ...], backup_dir: Path) -> BackupSet:
        sources = tuple(path for path in paths if path.exists())
        targets = tuple(backup_dir / source.name for source in sources)
        if len(set(targets)) != len(targets):
            raise ValueError("backup sources have duplicate file names")
        if any(path.is_symlink() or not path.is_file() for path in sources):
            raise ValueError("backup sources must be regular files")
        backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        for source, target in zip(sources, targets):
            copy_new_backup(source, target)
        return BackupSet(targets, sources)
