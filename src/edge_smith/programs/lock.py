"""Fingerprints of program files: trust on first use, then refuse any change.

The lock lives in ``private/`` because it names local paths. A program whose files change
is refused until ``edge-smith programs trust <name>`` accepts the new version, so results
are never mixed between two versions of a program without anyone noticing.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from edge_smith.errors import ConfigError, IntegrityError
from edge_smith.integrity import sha256_file

#: Version reported for a program that declares no file to fingerprint.
UNFINGERPRINTED = "unfingerprinted"
_SHORT = 12


def _digests(files: Sequence[Path]) -> dict[str, str]:
    digests = {}
    for path in files:
        if not path.is_file():
            raise ConfigError(f"programs.toml: file to fingerprint not found: {path.name}")
        digests[str(path)] = sha256_file(path)
    return digests


def _short(digests: dict[str, str]) -> str:
    joined = "\n".join(digests[key] for key in sorted(digests))
    return hashlib.sha256(joined.encode("ascii")).hexdigest()[:_SHORT]


class ProgramLock:
    """Record and check the SHA-256 of each program's files.

    Args:
        path: The private JSON lock file.
    """

    def __init__(self, path: Path) -> None:
        """Use the lock file at ``path`` (created on first record)."""
        self._path = path

    def _read(self) -> dict[str, dict[str, str]]:
        if not self._path.is_file():
            return {}
        data: dict[str, dict[str, str]] = json.loads(self._path.read_text(encoding="utf-8"))
        return data

    def _write(self, data: dict[str, dict[str, str]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", "utf-8")

    def is_recorded(self, name: str) -> bool:
        """Return True when the program's fingerprints were already recorded."""
        return name in self._read()

    def check(self, name: str, files: Sequence[Path]) -> str:
        """Return the program's short fingerprint, recording it on first use.

        Raises:
            IntegrityError: When a file differs from its recorded fingerprint.
        """
        if not files:
            return UNFINGERPRINTED
        data = self._read()
        digests = _digests(files)
        recorded = data.get(name)
        if recorded is None:
            data[name] = digests
            self._write(data)
        elif recorded != digests:
            raise IntegrityError(
                f"{name}: its files changed since they were fingerprinted. If you changed "
                f"them yourself, run 'edge-smith programs trust {name}'."
            )
        return _short(digests)

    def trust(self, name: str, files: Sequence[Path]) -> str:
        """Record the current fingerprints of a program and return the short one."""
        if not files:
            return UNFINGERPRINTED
        data = self._read()
        data[name] = _digests(files)
        self._write(data)
        return _short(data[name])
