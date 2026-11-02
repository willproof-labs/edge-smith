"""Tests for edge_smith.models.downloader and edge_smith.benchmarks.datasets."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from pathlib import Path

import pytest

from edge_smith.benchmarks.datasets import WIKITEXT_FILE, WikiTextDataset
from edge_smith.config import ModelCatalog, ModelSpec, SecurityPolicy
from edge_smith.errors import ForbiddenFormatError, UntrustedSourceError
from edge_smith.models.downloader import ModelDownloader, Snapshot, matching_files
from edge_smith.models.lockfile import ModelLock
from edge_smith.paths import ProjectPaths

POLICY = SecurityPolicy(frozenset({"ggml-org"}), frozenset({".gguf"}))
CATALOG = ModelCatalog(
    (
        ModelSpec("gemma4-e2b", "ggml-org/gemma-4-E2B-it-GGUF", ("*Q4_K_M*.gguf",)),
        ModelSpec("stranger", "someone/model-GGUF", ("*.gguf",)),
    )
)


class FakeHub:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.snapshots: list[tuple[str, str | None, tuple[str, ...]]] = []
        self.downloads: list[tuple[str, str]] = []

    def snapshot(
        self, repo: str, revision: str | None, patterns: tuple[str, ...], destination: Path
    ) -> Snapshot:
        self.snapshots.append((repo, revision, patterns))
        paths = []
        for name, data in self.files.items():
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            paths.append(path)
        return Snapshot(revision="0123abcd", files=paths)

    def download_file(self, repo: str, filename: str, repo_type: str, destination: Path) -> Path:
        self.downloads.append((repo, filename))
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / filename
        path.write_bytes(self.files[filename])
        return path


def make_downloader(project: ProjectPaths, hub: FakeHub) -> ModelDownloader:
    lock = ModelLock(
        project.model_lock_file,
        project.models_dir,
        POLICY.allowed_model_extensions,
        clock=lambda: date(2026, 11, 2),
    )
    return ModelDownloader(CATALOG, POLICY, project.models_dir, lock, hub)


def test_download_fetches_gguf_files_and_records_fingerprints(project: ProjectPaths) -> None:
    hub = FakeHub({"gemma-4-E2B-it-Q4_K_M.gguf": b"weights"})

    files = make_downloader(project, hub).download("gemma4-e2b")

    assert [path.name for path in files] == ["gemma-4-E2B-it-Q4_K_M.gguf"]
    assert files[0].parent == project.models_dir / "gemma4-e2b"
    assert hub.snapshots == [("ggml-org/gemma-4-E2B-it-GGUF", None, ("*Q4_K_M*.gguf",))]
    entry = ModelLock(project.model_lock_file, project.models_dir, frozenset({".gguf"})).verify(
        files[0]
    )
    assert entry.source == "ggml-org/gemma-4-E2B-it-GGUF@0123abcd"


def test_untrusted_publishers_are_refused_unless_allowed(project: ProjectPaths) -> None:
    hub = FakeHub({"model.gguf": b"weights"})
    downloader = make_downloader(project, hub)

    with pytest.raises(UntrustedSourceError, match="someone"):
        downloader.download("stranger")
    assert hub.snapshots == []
    assert downloader.download("stranger", allow_untrusted=True)


def test_only_files_matching_the_include_patterns_are_listed(tmp_path: Path) -> None:
    # A file already sitting in the folder (copied by hand) must not be recorded as if it
    # came from the repository, nor the hub's own cache files.
    for name in ("gemma-Q4_K_M.gguf", "hand-copied-Q2_K.gguf", ".cache/huggingface/x.gguf"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    files = matching_files(tmp_path, ("*Q4_K_M*.gguf",))

    assert [path.name for path in files] == ["gemma-Q4_K_M.gguf"]


def test_unexpected_file_types_are_deleted_and_refused(project: ProjectPaths) -> None:
    hub = FakeHub({"model.gguf": b"weights", "pytorch_model.bin": b"pickle"})

    with pytest.raises(ForbiddenFormatError):
        make_downloader(project, hub).download("gemma4-e2b")
    assert not (project.models_dir / "gemma4-e2b" / "pytorch_model.bin").exists()


def test_wikitext_is_downloaded_from_ggml_org_and_extracted(project: ProjectPaths) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("wikitext-2-raw/wiki.test.raw", " = Robert Boulter = \n")
    hub = FakeHub({"wikitext-2-raw-v1.zip": buffer.getvalue()})

    path = WikiTextDataset(project.datasets_dir, hub).prepare()

    assert path == project.datasets_dir / WIKITEXT_FILE
    assert path.read_text() == " = Robert Boulter = \n"
    assert hub.downloads == [("ggml-org/ci", "wikitext-2-raw-v1.zip")]
    assert not (project.datasets_dir / "wikitext-2-raw-v1.zip").exists()
    assert WikiTextDataset(project.datasets_dir, hub).prepare() == path  # cached
    assert len(hub.downloads) == 1
