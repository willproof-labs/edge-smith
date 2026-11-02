"""Privacy layer: keep anything that identifies the machine or its owner out of results.

Three pieces work together:

* :class:`MachineIdentity` publishes a random alias instead of the machine name.
* :class:`SensitiveTerms` gathers, locally and at run time, the strings that must never be
  published (host name, user name, home and repository paths, hardware serial numbers,
  personal terms from ``private/denylist.txt``). The list itself is never written to disk.
* :class:`Redactor` replaces those terms by neutral labels in text and JSON data, masks
  known identifying JSON keys, and reports leaks without printing the secret values.
"""

from __future__ import annotations

import json
import re
import secrets
import tomllib
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from edge_smith.paths import ProjectPaths

#: Terms shorter than this would cause false positives everywhere ("ai", "lab"...).
MIN_TERM_LENGTH = 3
REDACTED = "<redacted>"
#: Default account and host names: they identify nobody, and as whole words they would
#: make the commit guard refuse ordinary text ("run as root", "the user").
GENERIC_NAMES = frozenset(
    {
        "root",
        "admin",
        "administrator",
        "user",
        "guest",
        "dev",
        "test",
        "owner",
        "pi",
        "ubuntu",
        "debian",
        "vagrant",
        "runner",
        "codespace",
        "localhost",
        "home",
    }
)
_ALIAS_FILE = "machine.toml"
_TEXT_SUFFIXES = frozenset({".json", ".jsonl", ".txt", ".log", ".csv", ".md", ".yaml", ".yml"})


# ---------------------------------------------------------------------------
# Machine alias
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MachineIdentity:
    """The public name of this machine: a random alias stored in ``private/``."""

    alias: str

    @classmethod
    def load_or_create(
        cls,
        private_dir: Path,
        token: Callable[[], str] = lambda: secrets.token_hex(3),
    ) -> MachineIdentity:
        """Return the stored alias, creating ``machine-<random hex>`` the first time.

        The file can be edited by hand to choose a friendlier alias such as ``lab-laptop``.
        """
        path = private_dir / _ALIAS_FILE
        if path.is_file():
            with path.open("rb") as stream:
                return cls(str(tomllib.load(stream)["alias"]))
        alias = f"machine-{token()}"
        private_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "# Published instead of the machine name. You may rename it, e.g. lab-laptop.\n"
            f'alias = "{alias}"\n',
            encoding="utf-8",
        )
        return cls(alias)


# ---------------------------------------------------------------------------
# Sensitive terms
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SensitiveTerm:
    """A string that must never be published, and the label that replaces it."""

    value: str
    label: str


class SensitiveTerms:
    """An ordered collection of sensitive terms, longest first.

    Longest first matters: a home directory must be replaced before the user name it
    contains, otherwise ``/home/alice`` would become ``/home/<user>`` instead of ``<home>``.
    """

    def __init__(self, terms: Iterable[SensitiveTerm]) -> None:
        """Keep unique, long-enough terms sorted from longest to shortest."""
        unique: dict[str, SensitiveTerm] = {}
        for term in terms:
            value = term.value.strip()
            if len(value) >= MIN_TERM_LENGTH and value.lower() not in unique:
                unique[value.lower()] = SensitiveTerm(value, term.label)
        self._terms = sorted(unique.values(), key=lambda t: len(t.value), reverse=True)

    def __iter__(self) -> Iterator[SensitiveTerm]:
        """Iterate from the longest term to the shortest."""
        return iter(self._terms)

    def __len__(self) -> int:
        """Return the number of terms."""
        return len(self._terms)

    @classmethod
    def collect(
        cls,
        paths: ProjectPaths,
        home: Path,
        hostname: str,
        environ: Mapping[str, str],
        extra: Iterable[SensitiveTerm] = (),
    ) -> SensitiveTerms:
        """Gather the sensitive terms of this machine.

        Args:
            paths: The project, whose absolute location reveals the user's directories.
            home: The user's home directory.
            hostname: The machine's network name.
            environ: Environment variables (user and domain names).
            extra: Additional terms, e.g. serial numbers from the hardware inventory.
        """
        user = environ.get("USERNAME") or environ.get("USER") or ""
        domain = environ.get("USERDOMAIN", "")
        terms = [
            SensitiveTerm(str(paths.root), "<repo>"),
            SensitiveTerm(str(home), "<home>"),
            *(
                SensitiveTerm(value, label)
                for value, label in ((hostname, "<host>"), (user, "<user>"))
                if value.lower() not in GENERIC_NAMES
            ),
            *extra,
            *_deny_list(paths.private_dir / "denylist.txt"),
        ]
        if domain and domain.lower() != hostname.lower():
            terms.append(SensitiveTerm(domain, "<domain>"))
        return cls(terms)


def _deny_list(path: Path) -> list[SensitiveTerm]:
    """Read ``private/denylist.txt``: one term per line, ``#`` starts a comment."""
    if not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [SensitiveTerm(line, "<private>") for line in lines if line and line[0] != "#"]


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------
def _path_variants(value: str) -> set[str]:
    """Return a path as written natively, with forward slashes, and JSON-escaped."""
    return {value, value.replace("\\", "/"), value.replace("\\", "\\\\")}


def _pattern(term: SensitiveTerm) -> re.Pattern[str]:
    variants = sorted(_path_variants(term.value), key=len, reverse=True)
    alternatives = "|".join(re.escape(variant) for variant in variants)
    # Letters or digits around a match mean it is part of another word: leave it alone.
    # Angle brackets mean it is already a label such as <user>: redaction stays idempotent.
    return re.compile(rf"(?<![A-Za-z0-9<])(?:{alternatives})(?![A-Za-z0-9>])", re.IGNORECASE)


class Redactor:
    """Replace sensitive terms and mask identifying keys before anything is published.

    Args:
        terms: The terms to replace.
        redact_keys: JSON keys (case-insensitive) whose values are replaced entirely.
    """

    def __init__(self, terms: SensitiveTerms, redact_keys: frozenset[str] = frozenset()) -> None:
        """Pre-compile one pattern per term."""
        self._patterns = [(_pattern(term), term.label) for term in terms]
        self._keys = frozenset(key.lower() for key in redact_keys)

    def text(self, text: str) -> str:
        """Return ``text`` with every sensitive term replaced by its label."""
        for pattern, label in self._patterns:
            text = pattern.sub(label, text)
        return text

    def data(self, value: Any) -> Any:
        """Return a redacted copy of JSON-like data (dicts, lists, strings, numbers)."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, Mapping):
            return {
                key: REDACTED if str(key).lower() in self._keys else self.data(item)
                for key, item in value.items()
            }
        if isinstance(value, list | tuple):
            return [self.data(item) for item in value]
        return value

    def leaks(self, text: str) -> list[str]:
        """Return the labels of the sensitive terms found in ``text`` (never the values)."""
        return [label for pattern, label in self._patterns if pattern.search(text)]


def redact_directory(directory: Path, redactor: Redactor) -> list[Path]:
    """Redact, in place, the text and JSON files written by a third-party tool.

    Binary files and unknown file types are left untouched.

    Returns:
        The files that were modified.
    """
    changed = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        if path.suffix.lower() not in _TEXT_SUFFIXES:
            continue
        original = path.read_text(encoding="utf-8", errors="replace")
        cleaned = _redact_file_content(path, original, redactor)
        if cleaned != original:
            path.write_text(cleaned, encoding="utf-8")
            changed.append(path)
    return changed


def _redact_file_content(path: Path, content: str, redactor: Redactor) -> str:
    if path.suffix.lower() == ".json":
        try:
            return json.dumps(redactor.data(json.loads(content)), indent=2) + "\n"
        except json.JSONDecodeError:
            pass  # not really JSON: fall back to plain-text redaction
    return redactor.text(content)
