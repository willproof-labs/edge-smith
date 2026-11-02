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
from edge_smith.engines.installer import select_assets
from edge_smith.engines.release import Release, ReleaseAsset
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


# Asset names of a real llama.cpp release (b12017), to catch patterns that drift.
REAL_ASSETS = [
    "llama-b12017-bin-win-cpu-x64.zip",
    "llama-b12017-bin-win-cpu-arm64.zip",
    "llama-b12017-bin-win-cuda-12.4-x64.zip",
    "cudart-llama-bin-win-cuda-12.4-x64.zip",
    "llama-b12017-bin-win-cuda-13.4-x64.zip",
    "cudart-llama-bin-win-cuda-13.4-x64.zip",
    "llama-b12017-bin-win-cuda-13.4-arm64.zip",
    "cudart-llama-bin-win-cuda-13.4-arm64.zip",
    "llama-b12017-bin-win-vulkan-x64.zip",
    "llama-b12017-bin-win-vulkan-arm64.zip",
    "llama-b12017-bin-win-openvino-2026.4.1-x64.zip",
    "llama-b12017-bin-win-sycl-x64.zip",
    "llama-b12017-bin-win-rocm-10.0-x64.zip",
    "llama-b12017-bin-ubuntu-x64.tar.gz",
    "llama-b12017-bin-ubuntu-arm64.tar.gz",
    "llama-b12017-bin-ubuntu-vulkan-x64.tar.gz",
    "llama-b12017-bin-ubuntu-cuda-12.8-x64.tar.gz",
    "cudart-llama-b12017-bin-ubuntu-cuda-12.8-x64.tar.gz",
    "llama-b12017-bin-ubuntu-cuda-13.4-x64.tar.gz",
    "cudart-llama-b12017-bin-ubuntu-cuda-13.4-x64.tar.gz",
    "llama-b12017-bin-ubuntu-cuda-13.4-arm64.tar.gz",
    "llama-b12017-bin-ubuntu-rocm-10.0-x64.tar.gz",
    "llama-b12017-bin-ubuntu-openvino-2026.4.1-x64.tar.gz",
    "llama-b12017-bin-ubuntu-sycl-fp32-x64.tar.gz",
    "llama-b12017-bin-ubuntu-sycl-fp16-x64.tar.gz",
    "llama-b12017-bin-macos-arm64.tar.gz",
    "llama-b12017-bin-macos-x64.tar.gz",
]


def test_every_engine_pattern_matches_exactly_one_real_asset(project: ProjectPaths) -> None:
    release = Release(
        "b12017", tuple(ReleaseAsset(n, f"https://github.com/{n}", None) for n in REAL_ASSETS)
    )
    catalog = load_engine_catalog(project.config_dir / "engines.toml")

    for spec in catalog.engines.values():
        for system in ("windows", "linux", "macos"):
            patterns = spec.asset_patterns(system)
            assert len(select_assets(release, patterns)) == len(patterns), (spec.name, system)
