"""Tests for edge_smith.models.registry: turning 'name:quant' into a model file."""

from __future__ import annotations

import pytest

from edge_smith.errors import AmbiguousModelError, ModelNotFoundError
from edge_smith.models.registry import ModelReference, ModelRegistry
from edge_smith.paths import ProjectPaths
from tests.conftest import write_file


def test_reference_parsing() -> None:
    assert ModelReference.parse("gemma4-e2b:Q4_K_M") == ModelReference("gemma4-e2b", "Q4_K_M")
    assert ModelReference.parse("gemma4-e2b") == ModelReference("gemma4-e2b", None)
    assert str(ModelReference("gemma4-e2b", "Q8_0")) == "gemma4-e2b:Q8_0"


def test_resolve_by_name_and_quantization(project: ProjectPaths) -> None:
    directory = project.models_dir / "gemma4-e2b"
    q4 = write_file(directory / "gemma-4-E2B-it-Q4_K_M.gguf")
    write_file(directory / "gemma-4-E2B-it-Q8_0.gguf")

    assert ModelRegistry(project.models_dir).resolve("gemma4-e2b:q4_k_m") == q4


def test_resolve_ignores_vision_projectors_and_later_split_parts(project: ProjectPaths) -> None:
    directory = project.models_dir / "big"
    first = write_file(directory / "big-Q4_K_M-00001-of-00002.gguf")
    write_file(directory / "big-Q4_K_M-00002-of-00002.gguf")
    write_file(directory / "mmproj-big-f16.gguf")

    assert ModelRegistry(project.models_dir).resolve("big") == first


def test_resolve_ignores_multi_token_prediction_heads(project: ProjectPaths) -> None:
    # Regression (#6): ggml-org ships "mtp-" draft heads next to the model; they share its
    # quantization label and made "gemma4-e2b:Q8_0" ambiguous.
    directory = project.models_dir / "gemma4-e2b"
    model = write_file(directory / "gemma-4-E2B-it-Q8_0.gguf")
    write_file(directory / "mtp-gemma-4-E2B-it-Q8_0.gguf")
    write_file(directory / "mmproj-gemma-4-E2B-it-Q8_0.gguf")

    assert ModelRegistry(project.models_dir).resolve("gemma4-e2b:Q8_0") == model
    assert ModelRegistry(project.models_dir).files("gemma4-e2b") == [model]


def test_ambiguous_reference_must_name_a_quantization(project: ProjectPaths) -> None:
    directory = project.models_dir / "gemma4-e2b"
    write_file(directory / "a-Q4_K_M.gguf")
    write_file(directory / "a-Q8_0.gguf")

    with pytest.raises(AmbiguousModelError, match="Q4_K_M"):
        ModelRegistry(project.models_dir).resolve("gemma4-e2b")


def test_unknown_model_is_reported(project: ProjectPaths) -> None:
    with pytest.raises(ModelNotFoundError, match="nope"):
        ModelRegistry(project.models_dir).resolve("nope:Q4_K_M")


def test_an_existing_file_path_is_accepted_as_is(project: ProjectPaths) -> None:
    path = write_file(project.models_dir / "custom" / "my-model.gguf")

    assert ModelRegistry(project.models_dir).resolve(str(path)) == path
