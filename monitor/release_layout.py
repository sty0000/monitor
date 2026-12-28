from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class ReleaseLayout:
    root: Path

    @property
    def releases_dir(self) -> Path:
        return self.root / "releases"

    @property
    def current_path(self) -> Path:
        return self.root / "current.txt"

    def release_path(self, version: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", version):
            raise ValueError("release version must be a single directory name")
        target = self.releases_dir / version
        if not target.resolve().is_relative_to(self.releases_dir.resolve()):
            raise ValueError("release resolves outside the releases directory")
        return target


class ReleaseSwitcher:
    def __init__(self, layout: ReleaseLayout) -> None:
        self.layout = layout

    def switch(self, version: str, *, dry_run: bool = True) -> Path:
        target = self.layout.release_path(version)
        if dry_run:
            return target
        if not target.is_dir():
            raise FileNotFoundError(f"release does not exist: {target}")
        self.layout.root.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=self.layout.root, delete=False, encoding="utf-8") as marker:
            marker.write(version)
        Path(marker.name).replace(self.layout.current_path)
        return target

    def current(self) -> str | None:
        if not self.layout.current_path.exists():
            return None
        return self.layout.current_path.read_text(encoding="utf-8").strip() or None
