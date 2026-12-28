from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from .config import load_config


@dataclass(frozen=True)
class InstallPlan:
    target_dir: Path
    config_path: Path
    actions: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    backups: tuple[Path, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return {
            **data,
            "target_dir": str(self.target_dir),
            "config_path": str(self.config_path),
            "backups": [str(path) for path in self.backups],
        }


class PreflightChecker:
    def check(self, config_path: Path) -> dict[str, Any]:
        exists = config_path.is_file()
        valid = False
        if exists:
            try:
                load_config(config_path)
                valid = True
            except (OSError, yaml.YAMLError, AttributeError, TypeError, ValueError, OverflowError):
                # Parser errors may include literal credentials from the input.
                pass
        return {
            "ok": valid,
            "code": "PREFLIGHT",
            "config_path": str(config_path),
            "checks": {"config_exists": exists, "config_valid": valid},
        }


class InstallPlanner:
    def plan(self, target_dir: Path, config_path: Path) -> InstallPlan:
        actions = ["validate configuration", "create or reuse matching config backup"]
        warnings = ["platform deployment and service restart are not performed"]
        if config_path.exists():
            warnings.insert(0, "existing config will be preserved")
        backup = config_path.with_suffix(config_path.suffix + ".install.bak")
        return InstallPlan(target_dir, config_path, tuple(actions), tuple(warnings), (backup,))
