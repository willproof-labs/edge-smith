"""Versioned result storage: one JSON Lines file per measurement kind and machine.

``results/<kind>/<machine-alias>.jsonl`` keeps one record per line. Separate files per
machine mean that results measured on a laptop, a phone and a desktop can be committed from
each device without merge conflicts, and aggregated simply by reading every file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from edge_smith.config import SAFE_NAME
from edge_smith.errors import PrivacyError
from edge_smith.results.privacy import Redactor
from edge_smith.results.record import RunRecord


class ResultStore:
    """Append and read published run records.

    Args:
        results_dir: The local ``results/`` directory, which git ignores.
        redactor: Applied to every record before it is written.
    """

    def __init__(self, results_dir: Path, redactor: Redactor) -> None:
        """Create a store rooted at ``results_dir``."""
        self._root = results_dir
        self._redactor = redactor

    def append(self, record: RunRecord) -> Path:
        """Redact a record, check it, and append it to its file.

        Returns:
            The file the record was appended to.

        Raises:
            PrivacyError: When the kind or machine name is unsafe, or a sensitive term
                survives redaction.
        """
        for value in (record.kind, record.machine):
            if not SAFE_NAME.match(value):
                raise PrivacyError(f"Unsafe kind or machine name: {value!r}")
        line = json.dumps(self._redact(record), ensure_ascii=False)
        leaks = self._redactor.leaks(line)
        if leaks:  # defensive: redaction above should make this impossible
            raise PrivacyError(f"Record still contains sensitive terms: {', '.join(leaks)}")
        path = self._root / record.kind / f"{record.machine}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(line + "\n")
        return path

    def _redact(self, record: RunRecord) -> dict[str, Any]:
        """Redact terms everywhere, but mask keys only inside nested content.

        The masked keys of ``privacy.toml`` (``machine``, ``hostname``...) target reports of
        third-party tools; the record's own top-level fields, such as ``machine`` which
        holds the alias, are part of the schema and are kept.
        """
        return {
            key: self._redactor.text(value)
            if isinstance(value, str)
            else self._redactor.data(value)
            for key, value in record.to_dict().items()
        }

    def records(self, kind: str | None = None) -> list[RunRecord]:
        """Return every record, from every machine, optionally of one kind only."""
        pattern = f"{kind}/*.jsonl" if kind else "*/*.jsonl"
        records = []
        for path in sorted(self._root.glob(pattern)):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    records.append(RunRecord.from_dict(json.loads(line)))
        return records
