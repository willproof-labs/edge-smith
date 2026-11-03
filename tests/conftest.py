"""Shared pytest fixtures: a throw-away edge-smith project tree for each test."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from edge_smith.paths import ProjectPaths

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCK_FILE = "models.lock.json"


@pytest.fixture
def project(tmp_path: Path) -> ProjectPaths:
    """Return a temporary project that contains a copy of the real configuration files.

    The model lock is left out: it records the files this machine downloaded, and tests
    that simulate downloads must start from an empty lock, as on a new machine.
    """
    root = tmp_path.resolve() / "edge-smith"  # resolved: macOS temp dirs are symlinks
    shutil.copytree(
        REPO_ROOT / "config", root / "config", ignore=shutil.ignore_patterns(LOCK_FILE)
    )
    (root / "pyproject.toml").write_text("[project]\nname = 'edge-smith'\n", encoding="utf-8")
    for name in ("models", "engines", "datasets", "results", "private"):
        (root / name).mkdir()
    return ProjectPaths(root)


def write_file(path: Path, content: bytes | str = b"data") -> Path:
    """Create ``path`` (and its parents) with the given content and return it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_bytes(content)
    return path
