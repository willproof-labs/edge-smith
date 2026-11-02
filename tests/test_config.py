"""Tests for edge_smith.config: loading and validating the TOML configuration files."""

from __future__ import annotations

from pathlib import Path

import pytest

from edge_smith.config import (
    HardwarePublication,
    load_engine_catalog,
    load_model_catalog,
    load_privacy_policy,
    load_security_policy,
)
from edge_smith.errors import ConfigError
from edge_smith.paths import ProjectPaths
from tests.conftest import write_file


def test_repository_configuration_files_are_valid(project: ProjectPaths) -> None:
    security = load_security_policy(project.config_dir / "security.toml")
    privacy = load_privacy_policy(project.config_dir / "privacy.toml")
    engines = load_engine_catalog(project.config_dir / "engines.toml")
    models = load_model_catalog(project.config_dir / "models.toml")

    assert "ggml-org" in security.trusted_hf_publishers
    assert security.allowed_model_extensions == frozenset({".gguf"})
    assert privacy.publish_hardware is HardwarePublication.CLASS
    assert "cuda" in engines.engines
    assert any(model.name == "gemma4-e2b" for model in models.models)


def test_engine_assets_are_selected_per_operating_system(project: ProjectPaths) -> None:
    catalog = load_engine_catalog(project.config_dir / "engines.toml")
    cuda = catalog.engines["cuda"]

    assert cuda.asset_patterns("windows")
    assert cuda.asset_patterns("plan9") == ()


def test_model_include_patterns_must_target_gguf_files(tmp_path: Path) -> None:
    path = write_file(
        tmp_path / "models.toml",
        '[[models]]\nname = "bad"\nrepo = "ggml-org/x"\ninclude = ["*.bin"]\n',
    )

    with pytest.raises(ConfigError, match=r"\.gguf"):
        load_model_catalog(path)


def test_missing_required_field_is_reported_with_the_file_name(tmp_path: Path) -> None:
    path = write_file(tmp_path / "models.toml", '[[models]]\nname = "x"\n')

    with pytest.raises(ConfigError, match=r"models\.toml.*repo"):
        load_model_catalog(path)


def test_invalid_publication_level_is_rejected(tmp_path: Path) -> None:
    path = write_file(tmp_path / "privacy.toml", 'publish_hardware = "everything"\n')

    with pytest.raises(ConfigError, match="publish_hardware"):
        load_privacy_policy(path)


def test_malformed_toml_is_reported_as_config_error(tmp_path: Path) -> None:
    path = write_file(tmp_path / "security.toml", "this is = = not toml")

    with pytest.raises(ConfigError, match=r"security\.toml"):
        load_security_policy(path)
