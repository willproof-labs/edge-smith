"""The results archive: measure locally, publish deliberately.

Every measurement stays in the local ``results/`` directory, which git ignores.
``edge-smith results publish`` copies the result files to an archive directory, typically a
clone of a private repository such as ``edge-smith-results``:

* the archive must already exist: a typo never creates a stray directory;
* every file is checked for private information first, and nothing is copied if one leaks;
* JSON Lines files are merged line by line, so publishing twice adds nothing;
* the archive carries a format version (:data:`FORMAT_FILE`), so that other tools reading
  it know which layout to expect.

edge-smith never commits or pushes: the user reviews the archive and commits it.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from edge_smith.config import ResultsSettings
from edge_smith.errors import ConfigError, PrivacyError
from edge_smith.results.privacy import Redactor

#: Environment variable that points to the archive, overriding ``config/results.toml``.
ARCHIVE_VARIABLE = "EDGE_SMITH_RESULTS_ARCHIVE"
#: File, at the root of the archive, that names its format.
FORMAT_FILE = "edge-smith-archive.json"
#: Version of the archive layout described in docs/en/ARCHIVE.md.
FORMAT_VERSION = 1


def resolve_archive(
    root: Path, settings: ResultsSettings, environ: Mapping[str, str] | None = None
) -> Path:
    """Return the archive directory: the environment variable, else ``results.toml``.

    Relative paths are resolved against the project root.
    """
    environ = os.environ if environ is None else environ
    value = environ.get(ARCHIVE_VARIABLE) or settings.archive
    path = Path(value)
    return path if path.is_absolute() else (root / path).resolve()


@dataclass(frozen=True)
class PublishSummary:
    """What a publication copied (or would copy, in a dry run)."""

    files: int
    new_records: int


def _result_files(results_dir: Path) -> list[Path]:
    """Every result file: JSON Lines records and JSON hardware summaries, never reports."""
    files = [*results_dir.glob("*/*.jsonl"), *results_dir.glob("hardware/*.json")]
    return sorted(path for path in files if path.is_file())


class ResultArchive:
    """Publish local result files into an archive directory.

    Args:
        archive_dir: The archive (it must exist).
        redactor: Detects private information in the files to publish.
    """

    def __init__(self, archive_dir: Path, redactor: Redactor) -> None:
        """Use the archive at ``archive_dir``."""
        self._archive = archive_dir
        self._redactor = redactor

    def _check_archive(self) -> None:
        if not self._archive.is_dir():
            raise ConfigError(
                f"results archive not found: {self._archive}. Create it (for example by "
                f"cloning your results repository there), or set {ARCHIVE_VARIABLE}."
            )
        marker = self._archive / FORMAT_FILE
        if marker.is_file():
            found = json.loads(marker.read_text(encoding="utf-8")).get("format")
            if found != FORMAT_VERSION:
                raise ConfigError(
                    f"{FORMAT_FILE}: archive format {found}, this edge-smith writes format "
                    f"{FORMAT_VERSION}; publish into another archive or upgrade edge-smith"
                )

    def _check_privacy(self, results_dir: Path, files: list[Path]) -> None:
        leaks = []
        for path in files:
            labels = self._redactor.leaks(path.read_text(encoding="utf-8"))
            if labels:
                leaks.append(f"{path.relative_to(results_dir).as_posix()} ({', '.join(labels)})")
        if leaks:
            raise PrivacyError(
                "private information found, nothing was published: " + "; ".join(leaks)
            )

    @staticmethod
    def _new_lines(source: Path, target: Path) -> list[str]:
        known = set(target.read_text(encoding="utf-8").splitlines()) if target.is_file() else set()
        lines = [line for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [line for line in dict.fromkeys(lines) if line not in known]

    def publish(self, results_dir: Path, dry_run: bool = False) -> PublishSummary:
        """Copy the result files of ``results_dir`` into the archive.

        Raises:
            ConfigError: When the archive is missing or has another format.
            PrivacyError: When a file contains private information (nothing is copied).
        """
        self._check_archive()
        files = _result_files(results_dir)
        self._check_privacy(results_dir, files)
        new_records = 0
        for source in files:
            target = self._archive / source.relative_to(results_dir)
            if source.suffix == ".jsonl":
                lines = self._new_lines(source, target)
                new_records += len(lines)
                if lines and not dry_run:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("a", encoding="utf-8", newline="\n") as stream:
                        stream.writelines(line + "\n" for line in lines)
            elif not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source.read_text(encoding="utf-8"), "utf-8", newline="\n")
        if not dry_run:
            marker = {"format": FORMAT_VERSION, "producer": "edge-smith"}
            (self._archive / FORMAT_FILE).write_text(
                json.dumps(marker, indent=2) + "\n", "utf-8", newline="\n"
            )
        return PublishSummary(files=len(files), new_records=new_records)
