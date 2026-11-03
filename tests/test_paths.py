"""Tests for edge_smith.paths: where every file of the project lives."""

from __future__ import annotations

from pathlib import Path

import pytest

from edge_smith.errors import ProjectNotFoundError
from edge_smith.paths import ProjectPaths


def test_directories_are_derived_from_the_root(tmp_path: Path) -> None:
    paths = ProjectPaths(tmp_path)

    assert paths.config_dir == tmp_path / "config"
    assert paths.models_dir == tmp_path / "models"
    assert paths.engines_dir == tmp_path / "engines"
    assert paths.datasets_dir == tmp_path / "datasets"
    assert paths.results_dir == tmp_path / "results"
    assert paths.private_dir == tmp_path / "private"
    assert paths.model_lock_file == tmp_path / "config" / "models.lock.json"


def test_discover_walks_up_to_the_project_root(project: ProjectPaths) -> None:
    nested = project.results_dir / "speed" / "deep"
    nested.mkdir(parents=True)

    assert ProjectPaths.discover(start=nested, environ={}).root == project.root


def test_discover_prefers_the_edge_smith_home_variable(
    project: ProjectPaths, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    found = ProjectPaths.discover(start=elsewhere, environ={"EDGE_SMITH_HOME": str(project.root)})

    assert found.root == project.root


def test_discover_fails_outside_a_project(tmp_path: Path) -> None:
    with pytest.raises(ProjectNotFoundError):
        ProjectPaths.discover(start=tmp_path, environ={})


def test_test_projects_never_inherit_the_machines_model_lock(project: ProjectPaths) -> None:
    # Regression (#6): once the lab's real lock was committed, its fingerprints rejected the
    # fake files that tests download under the same names.
    assert project.model_lock_file.name == "models.lock.json"
    assert not project.model_lock_file.exists()
    assert (project.config_dir / "models.toml").is_file()
