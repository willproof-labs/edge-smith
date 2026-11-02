"""SHA-256 fingerprints, used to verify engines, models and datasets."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from edge_smith.errors import IntegrityError

_CHUNK_SIZE = 1024 * 1024  # 1 MiB: model files are read in pieces, never whole
_HEX_DIGEST = re.compile(r"^[0-9a-f]{64}$")


def sha256_file(path: Path) -> str:
    """Return the SHA-256 of a file as 64 lower-case hexadecimal characters."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_digest(digest: str) -> str:
    """Return ``digest`` without its optional ``sha256:`` prefix, in lower case.

    Raises:
        IntegrityError: When the value is not a SHA-256 digest.
    """
    value = digest.strip().lower().removeprefix("sha256:")
    if not _HEX_DIGEST.match(value):
        raise IntegrityError(f"Not a SHA-256 digest: {digest!r}")
    return value


def verify_sha256(path: Path, expected: str) -> None:
    """Check that a file has the expected SHA-256.

    Args:
        path: File to check.
        expected: Expected digest, with or without the ``sha256:`` prefix.

    Raises:
        IntegrityError: When the digests differ.
    """
    wanted = normalize_digest(expected)
    actual = sha256_file(path)
    if actual != wanted:
        raise IntegrityError(
            f"{path.name}: SHA-256 mismatch (expected {wanted}, got {actual}). "
            "The file is corrupted or was modified; delete it and download it again."
        )
