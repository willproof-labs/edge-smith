"""Tests for edge_smith.models.lockfile: trust-on-first-use fingerprints of model files."""

from __future__ import annotations

import json
from datetime import date

import pytest

from edge_smith.errors import ForbiddenFormatError, IntegrityError, UnlockedModelError
from edge_smith.models.lockfile import ModelLock
from edge_smith.paths import ProjectPaths
from tests.conftest import write_file

TODAY = date(2026, 11, 2)


def make_lock(project: ProjectPaths) -> ModelLock:
    return ModelLock(
        lock_file=project.model_lock_file,
        models_dir=project.models_dir,
        allowed_extensions=frozenset({".gguf"}),
        clock=lambda: TODAY,
    )


def test_first_record_stores_fingerprint_and_metadata(project: ProjectPaths) -> None:
    model = write_file(project.models_dir / "gemma" / "gemma-Q4_K_M.gguf", b"weights")
    lock = make_lock(project)

    entry = lock.record(model, source="ggml-org/gemma")

    stored = json.loads(project.model_lock_file.read_text(encoding="utf-8"))
    assert stored["files"]["gemma/gemma-Q4_K_M.gguf"]["sha256"] == entry.sha256
    assert entry.size == len(b"weights")
    assert entry.source == "ggml-org/gemma"
    assert entry.recorded == "2026-11-02"


def test_verify_passes_for_an_unchanged_file(project: ProjectPaths) -> None:
    model = write_file(project.models_dir / "m" / "m.gguf", b"weights")
    make_lock(project).record(model, source="ggml-org/m")

    make_lock(project).verify(model)  # a fresh instance reads the saved lock


def test_verify_detects_a_modified_file(project: ProjectPaths) -> None:
    model = write_file(project.models_dir / "m" / "m.gguf", b"weights")
    make_lock(project).record(model, source="ggml-org/m")
    model.write_bytes(b"tampered")

    with pytest.raises(IntegrityError, match="m/m.gguf"):
        make_lock(project).verify(model)


def test_recording_again_never_overwrites_a_different_fingerprint(project: ProjectPaths) -> None:
    model = write_file(project.models_dir / "m" / "m.gguf", b"weights")
    lock = make_lock(project)
    lock.record(model, source="ggml-org/m")
    model.write_bytes(b"tampered")

    with pytest.raises(IntegrityError):
        lock.record(model, source="ggml-org/m")


def test_verify_refuses_a_file_that_was_never_recorded(project: ProjectPaths) -> None:
    model = write_file(project.models_dir / "m" / "m.gguf")

    with pytest.raises(UnlockedModelError):
        make_lock(project).verify(model)


def test_pickle_formats_are_refused(project: ProjectPaths) -> None:
    model = write_file(project.models_dir / "m" / "pytorch_model.bin")

    with pytest.raises(ForbiddenFormatError, match=r"\.bin"):
        make_lock(project).record(model, source="ggml-org/m")


def test_hub_cache_is_not_unrecorded(project: ProjectPaths) -> None:
    """huggingface_hub keeps its download metadata next to the models (#59).

    Given a recorded model and the files the hub leaves in its cache,
    when unrecorded files are listed, then there is none.
    """
    model = write_file(project.models_dir / "m" / "m.gguf", b"weights")
    lock = make_lock(project)
    lock.record(model, source="ggml-org/m")
    for name in (
        ".gitignore",
        ".gitignore.lock",
        "CACHEDIR.TAG",
        "download/m.gguf.metadata",
        "download/m.gguf.lock",
        "download/hash.etag.incomplete",
        "trees/abc.json",
        "trees/abc.tmp",
    ):
        write_file(project.models_dir / "m" / ".cache" / "huggingface" / name)

    assert lock.unrecorded_files() == []


def test_model_in_hub_cache_is_unrecorded(project: ProjectPaths) -> None:
    """The registry can load a GGUF file from the cache, so it must stay visible (#59).

    Given a model file nobody recorded in the hub's cache, when unrecorded files are
    listed, then it is reported: the security audit relies on this list.
    """
    hidden = write_file(project.models_dir / "m" / ".cache" / "huggingface" / "m-Q4_K_M.gguf")

    assert make_lock(project).unrecorded_files() == [hidden]


def test_refused_format_is_unrecorded(project: ProjectPaths) -> None:
    """A file that is not a model is reported outside the hub's cache (#59)."""
    refused = write_file(project.models_dir / "m" / "weights.bin")

    assert make_lock(project).unrecorded_files() == [refused]


def test_unknown_file_in_hub_cache_is_unrecorded(project: ProjectPaths) -> None:
    """Only the files huggingface_hub writes are left out of its cache (#59).

    Given files the hub never writes, when unrecorded files are listed,
    then they are reported, even next to its own metadata.
    """
    cache = project.models_dir / "m" / ".cache" / "huggingface"
    unknown = [write_file(cache / name) for name in ("download/evil.bin", "evil.json")]

    assert make_lock(project).unrecorded_files() == unknown
