"""Commit guard: refuse commits that would publish private information.

A git ``pre-commit`` hook runs ``edge-smith guard --staged``. The guard reads the staged
version of each file (what would really be committed, not the working copy), searches it
for the sensitive terms of this machine, and reports file, line and label, never the
secret value itself, so the output can be pasted in an issue safely.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from edge_smith.process import CommandRunner
from edge_smith.results.privacy import Redactor

HOOK_MARKER = "edge-smith guard --staged"
_HOOK = f"""#!/bin/sh
# Installed by edge-smith: refuse commits that contain private information.
# See docs/en/SECURITY.md (docs/fr/SECURITY.md). Bypassing it with --no-verify is your call.
exec poetry run {HOOK_MARKER}
"""
_BINARY_SUFFIXES = frozenset(
    {".gguf", ".bin", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".zip", ".gz", ".parquet", ".kld"}
)


@dataclass(frozen=True)
class Leak:
    """A sensitive term found in a file."""

    file: str
    line: int
    label: str

    def __str__(self) -> str:
        """Return ``file:line  label``."""
        return f"{self.file}:{self.line}  contains {self.label}"


class CommitGuard:
    """Scan staged or tracked files for private information.

    Args:
        repo_root: Root of the git repository.
        redactor: Knows the sensitive terms.
        runner: Runs git.
    """

    def __init__(self, repo_root: Path, redactor: Redactor, runner: CommandRunner) -> None:
        """Store the collaborators."""
        self._root = repo_root
        self._redactor = redactor
        self._runner = runner

    def _git(self, *args: str) -> str:
        return self._runner.run(["git", "-C", str(self._root), *args]).check().stdout

    @staticmethod
    def _names(output: str) -> list[str]:
        return [name for name in output.replace("\n", "\0").split("\0") if name]

    def scan_staged(self) -> list[Leak]:
        """Scan the staged content of added, copied, modified and renamed files."""
        names = self._names(
            self._git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
        )
        return [
            leak
            for name in names
            if Path(name).suffix.lower() not in _BINARY_SUFFIXES
            for leak in self.scan_text(name, self._git("show", f":{name}"))
        ]

    def scan_tracked(self) -> list[Leak]:
        """Scan every file tracked by git, as it is on disk."""
        leaks = []
        for name in self._names(self._git("ls-files", "-z")):
            path = self._root / name
            if path.suffix.lower() in _BINARY_SUFFIXES or not path.is_file():
                continue
            data = path.read_bytes()
            if b"\0" not in data[:8192]:  # skip binary files
                leaks += self.scan_text(name, data.decode("utf-8", errors="replace"))
        return leaks

    def scan_text(self, name: str, text: str) -> list[Leak]:
        """Return the leaks of one file's content (and of its name)."""
        leaks = [Leak(name, 0, label) for label in self._redactor.leaks(name)]
        for number, line in enumerate(text.splitlines(), start=1):
            leaks += [Leak(name, number, label) for label in self._redactor.leaks(line)]
        return leaks

    @property
    def hook_path(self) -> Path:
        """Location of the git pre-commit hook."""
        return self._root / ".git" / "hooks" / "pre-commit"

    def hook_installed(self) -> bool:
        """Return True when the pre-commit hook runs the guard."""
        return self.hook_path.is_file() and HOOK_MARKER in self.hook_path.read_text(
            encoding="utf-8", errors="replace"
        )

    def install_hook(self) -> Path:
        """Write the pre-commit hook (an existing different hook is kept as ``.bak``)."""
        hook = self.hook_path
        hook.parent.mkdir(parents=True, exist_ok=True)
        if hook.is_file() and not self.hook_installed():
            hook.replace(hook.with_suffix(".bak"))
        hook.write_text(_HOOK, encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        return hook
