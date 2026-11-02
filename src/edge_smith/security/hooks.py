"""The commit-msg hook: WillProof Labs commit conventions, checked before each commit.

The rules live in ``scripts/commit_conventions.py``, a copy of the organization's checker
(willproof-labs/.github). The CI checks them again on every pull request.
"""

from __future__ import annotations

from pathlib import Path

_COMMIT_MSG_HOOK = """#!/bin/sh
# Installed by edge-smith: check the commit message conventions of WillProof Labs.
exec poetry run python scripts/commit_conventions.py "$1"
"""


def install_commit_msg_hook(repo_root: Path) -> Path:
    """Write ``.git/hooks/commit-msg`` and return its path."""
    hook = repo_root / ".git" / "hooks" / "commit-msg"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(_COMMIT_MSG_HOOK, encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    return hook
