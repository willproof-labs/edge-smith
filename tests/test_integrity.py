"""Tests for edge_smith.integrity: SHA-256 fingerprints of files."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from edge_smith.errors import IntegrityError
from edge_smith.integrity import sha256_file, verify_sha256
from tests.conftest import write_file


def test_sha256_file_matches_hashlib(tmp_path: Path) -> None:
    content = b"edge-smith" * 100_000  # larger than one read chunk
    path = write_file(tmp_path / "blob.bin", content)

    assert sha256_file(path) == hashlib.sha256(content).hexdigest()


def test_verify_accepts_the_right_digest_with_or_without_prefix(tmp_path: Path) -> None:
    path = write_file(tmp_path / "blob.bin", b"abc")
    digest = hashlib.sha256(b"abc").hexdigest()

    verify_sha256(path, digest)
    verify_sha256(path, f"sha256:{digest.upper()}")


def test_verify_rejects_a_modified_file(tmp_path: Path) -> None:
    path = write_file(tmp_path / "blob.bin", b"abc")

    with pytest.raises(IntegrityError, match=r"blob\.bin"):
        verify_sha256(path, hashlib.sha256(b"abd").hexdigest())
