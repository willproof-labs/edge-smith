"""Repository hygiene: what must never be committed."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def tracked_files() -> list[Path]:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    output = subprocess.run(  # noqa: S603 - fixed git command
        ["git", "-C", str(ROOT), "ls-files", "-z"],  # noqa: S607 - git from PATH
        capture_output=True,
        check=True,
    ).stdout.decode()
    return [ROOT / name for name in output.split("\0") if name]


def test_no_cache_or_build_directory_is_tracked() -> None:
    forbidden = {".ruff_cache", ".mypy_cache", ".pytest_cache", "__pycache__", "dist", ".venv"}
    for path in tracked_files():
        assert not forbidden & set(path.relative_to(ROOT).parts), path
