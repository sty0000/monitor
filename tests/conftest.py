from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path

import pytest


# Use the workspace's recycle-bin helper if installed. Other environments
# (including Linux CI) use pytest's standard tmp_path fixture.
_trash = Path.home() / ".agent-safety" / "to-trash.ps1"
if os.name == "nt" and _trash.is_file():
    @pytest.fixture(scope="session")
    def _scratch():
        root = Path(__file__).resolve().parents[1] / ".agent_tmp"
        path = root / ("pytest-" + uuid.uuid4().hex)
        path.mkdir(parents=True)
        yield path
        if path.resolve() != path:
            raise RuntimeError("unexpected pytest scratch directory")
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", str(_trash), "-Path", str(path)], check=True)

    @pytest.fixture
    def tmp_path(_scratch: Path) -> Path:
        path = _scratch / uuid.uuid4().hex
        path.mkdir()
        return path
