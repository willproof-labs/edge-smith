"""Trust-on-first-use fingerprints of model files (``config/models.lock.json``).

The first time a model file is downloaded, its SHA-256, size, source repository and the
day of download are recorded. Every later use verifies the file against that record, so a
file that is modified on disk, or re-downloaded with different content, is detected instead
of silently changing benchmark results. The lock file contains no machine information and
is meant to be versioned.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path, PurePath

from edge_smith.errors import ForbiddenFormatError, IntegrityError, UnlockedModelError
from edge_smith.integrity import sha256_file

LOCK_FORMAT_VERSION = 1
#: Where huggingface_hub keeps its download metadata, inside each model's directory.
_HUB_CACHE = (".cache", "huggingface")
#: The only files huggingface_hub writes there; ``trees/*.tmp`` is an interrupted write.
_HUB_FILES = (
    ".gitignore",
    "CACHEDIR.TAG",
    "*.metadata",
    "*.lock",
    "*.incomplete",
    "trees/*.json",
    "trees/*.tmp",
)


@dataclass(frozen=True)
class LockEntry:
    """The recorded fingerprint of one model file."""

    sha256: str
    size: int
    source: str
    recorded: str  # ISO day only: a precise time would add nothing but traceability


class ModelLock:
    """Read, record and verify model fingerprints.

    Args:
        lock_file: The JSON lock file (created on first record).
        models_dir: Directory that contains the models; keys are relative to it.
        allowed_extensions: File extensions accepted as models, e.g. ``{".gguf"}``.
        clock: Returns today's date; injectable for tests.
    """

    def __init__(
        self,
        lock_file: Path,
        models_dir: Path,
        allowed_extensions: frozenset[str],
        clock: Callable[[], date] = date.today,
    ) -> None:
        """Load the lock file if it exists."""
        self._lock_file = lock_file
        self._models_dir = models_dir
        self._allowed = allowed_extensions
        self._clock = clock
        self._entries: dict[str, LockEntry] = self._load()

    @property
    def entries(self) -> Mapping[str, LockEntry]:
        """All recorded entries, keyed by path relative to the models directory."""
        return dict(self._entries)

    def record(self, path: Path, source: str) -> LockEntry:
        """Record the fingerprint of a newly downloaded file.

        Recording an unchanged file again is harmless. A file whose content differs from
        its record is never re-recorded silently.

        Raises:
            ForbiddenFormatError: When the file type is not allowed.
            IntegrityError: When the file differs from an existing record.
        """
        key = self._key(path)
        digest = sha256_file(path)
        existing = self._entries.get(key)
        if existing is not None:
            self._compare(key, existing, digest)
            return existing
        entry = LockEntry(
            sha256=digest,
            size=path.stat().st_size,
            source=source,
            recorded=self._clock().isoformat(),
        )
        self._entries[key] = entry
        self._save()
        return entry

    def verify(self, path: Path) -> LockEntry:
        """Check a file against its record and return the record.

        Raises:
            ForbiddenFormatError: When the file type is not allowed.
            UnlockedModelError: When the file was never recorded.
            IntegrityError: When the file was modified.
        """
        key = self._key(path)
        entry = self._entries.get(key)
        if entry is None:
            raise UnlockedModelError(
                f"{key} has no fingerprint in {self._lock_file.name}. "
                "Download models with 'edge-smith models download' so they are recorded."
            )
        if path.stat().st_size != entry.size:  # cheap check before hashing gigabytes
            raise IntegrityError(f"{key}: size changed since {entry.recorded}")
        self._compare(key, entry, sha256_file(path))
        return entry

    def unrecorded_files(self) -> list[Path]:
        """Return the files under the models directory that have no fingerprint.

        The metadata of huggingface_hub is left out: it is not a model, and it hid the
        real warnings (#59).
        """
        files = (p for p in self._models_dir.rglob("*") if p.is_file())
        return sorted(
            p
            for p in files
            if self._relative(p) not in self._entries and not self._is_hub_metadata(p)
        )

    def _is_hub_metadata(self, path: Path) -> bool:
        """Return True for a file huggingface_hub writes in its cache, and for no other."""
        inside_model = path.relative_to(self._models_dir).parts[1:]
        depth = len(_HUB_CACHE)
        if inside_model[:depth] != _HUB_CACHE:
            return False
        name = PurePath(*inside_model[depth:])
        return any(name.match(pattern) for pattern in _HUB_FILES)

    def _compare(self, key: str, entry: LockEntry, digest: str) -> None:
        if digest != entry.sha256:
            raise IntegrityError(
                f"{key}: content differs from the fingerprint recorded on {entry.recorded}. "
                "Delete the file and download it again; remove its lock entry only if you "
                "trust the new version."
            )

    def _relative(self, path: Path) -> str:
        return path.resolve().relative_to(self._models_dir.resolve()).as_posix()

    def _key(self, path: Path) -> str:
        if path.suffix.lower() not in self._allowed:
            allowed = ", ".join(sorted(self._allowed))
            raise ForbiddenFormatError(
                f"{path.name}: '{path.suffix}' files are not allowed as models (allowed: "
                f"{allowed}). Pickle-based formats can execute code when loaded."
            )
        try:
            return self._relative(path)
        except ValueError:
            raise UnlockedModelError(
                f"{path.name} is outside the models directory; only files under models/ "
                "can be locked."
            ) from None

    def _load(self) -> dict[str, LockEntry]:
        if not self._lock_file.is_file():
            return {}
        raw = json.loads(self._lock_file.read_text(encoding="utf-8"))
        return {key: LockEntry(**value) for key, value in raw.get("files", {}).items()}

    def _save(self) -> None:
        payload = {
            "version": LOCK_FORMAT_VERSION,
            "files": {key: asdict(self._entries[key]) for key in sorted(self._entries)},
        }
        self._lock_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._lock_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self._lock_file)  # atomic: never a half-written lock file
