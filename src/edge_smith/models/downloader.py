"""Downloading GGUF models from Hugging Face, with publisher and format checks.

Before anything is downloaded, the publisher of the repository must be in the trusted list
of ``config/security.toml``. Only GGUF patterns can be requested (enforced when
``models.toml`` is loaded), any other file that still arrives is deleted, and every file is
fingerprinted in the model lock file together with the exact repository commit.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Protocol

from edge_smith.config import ModelCatalog, SecurityPolicy
from edge_smith.errors import ForbiddenFormatError, UntrustedSourceError
from edge_smith.models.lockfile import ModelLock


@dataclass(frozen=True)
class Snapshot:
    """Files obtained from one repository revision."""

    revision: str
    files: list[Path]


def matching_files(directory: Path, patterns: Iterable[str]) -> list[Path]:
    """Return the files under ``directory`` whose name matches one of ``patterns``.

    Hidden directories (the hub's ``.cache``) are skipped, and so are files that do not
    match: a file copied there by hand is never mistaken for a downloaded one.
    """
    wanted = tuple(patterns)
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file()
        and not any(part.startswith(".") for part in path.relative_to(directory).parts)
        and any(
            fnmatch(path.relative_to(directory).as_posix(), p) or fnmatch(path.name, p)
            for p in wanted
        )
    )


class HubClient(Protocol):
    """The Hugging Face operations edge-smith needs (faked in tests)."""

    def snapshot(
        self, repo: str, revision: str | None, patterns: tuple[str, ...], destination: Path
    ) -> Snapshot:
        """Download the files of ``repo`` matching ``patterns`` into ``destination``."""
        ...

    def download_file(self, repo: str, filename: str, repo_type: str, destination: Path) -> Path:
        """Download one file of a model or dataset repository into ``destination``."""
        ...


class HuggingFaceHubClient:
    """:class:`HubClient` backed by the official ``huggingface_hub`` library."""

    def snapshot(
        self, repo: str, revision: str | None, patterns: tuple[str, ...], destination: Path
    ) -> Snapshot:
        """Resolve the revision to a commit, then download the matching files."""
        from huggingface_hub import HfApi, snapshot_download  # lazy: heavy import

        commit = HfApi().model_info(repo, revision=revision).sha or (revision or "main")
        snapshot_download(
            repo_id=repo,
            revision=commit,
            allow_patterns=list(patterns),
            local_dir=destination,
        )
        return Snapshot(revision=commit, files=matching_files(destination, patterns))

    def download_file(self, repo: str, filename: str, repo_type: str, destination: Path) -> Path:
        """Download a single file."""
        from huggingface_hub import hf_hub_download

        return Path(
            hf_hub_download(
                repo_id=repo, filename=filename, repo_type=repo_type, local_dir=destination
            )
        )


class ModelDownloader:
    """Download the models of the catalog into ``models/<name>/``.

    Args:
        catalog: Known models.
        policy: Trusted publishers and allowed file types.
        models_dir: The ``models/`` directory.
        lock: Records fingerprints of the downloaded files.
        hub: Access to Hugging Face.
    """

    def __init__(
        self,
        catalog: ModelCatalog,
        policy: SecurityPolicy,
        models_dir: Path,
        lock: ModelLock,
        hub: HubClient,
    ) -> None:
        """Store the collaborators."""
        self._catalog = catalog
        self._policy = policy
        self._models_dir = models_dir
        self._lock = lock
        self._hub = hub

    def download(self, name: str, allow_untrusted: bool = False) -> list[Path]:
        """Download one model and return its GGUF files.

        Raises:
            UntrustedSourceError: When the publisher is not trusted and not explicitly allowed.
            ForbiddenFormatError: When a file of a forbidden type was received (it is deleted).
            IntegrityError: When a file differs from its recorded fingerprint.
        """
        spec = self._catalog.get(name)
        if spec.publisher not in self._policy.trusted_hf_publishers and not allow_untrusted:
            raise UntrustedSourceError(
                f"'{spec.publisher}' is not a trusted publisher (security.toml). Check the "
                "repository, then add the publisher or pass --allow-untrusted."
            )
        snapshot = self._hub.snapshot(
            spec.repo, spec.revision, spec.include, self._models_dir / spec.name
        )
        self._reject_forbidden(snapshot.files)
        source = f"{spec.repo}@{snapshot.revision}"
        for path in snapshot.files:
            self._lock.record(path, source=source)
        return snapshot.files

    def _reject_forbidden(self, files: list[Path]) -> None:
        forbidden = [
            p for p in files if p.suffix.lower() not in self._policy.allowed_model_extensions
        ]
        for path in forbidden:
            path.unlink(missing_ok=True)
        if forbidden:
            names = ", ".join(path.name for path in forbidden)
            raise ForbiddenFormatError(f"Forbidden files received and deleted: {names}")
