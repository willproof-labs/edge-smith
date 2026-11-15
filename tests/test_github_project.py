"""Tests for the GitHub project files of edge-smith.

Issue forms, the pull request template and the contribution rules come from the
organization (willproof-labs/.github); this repository only keeps what is its own.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORG_LABELS = {
    "type:bug",
    "type:feature",
    "type:experiment",
    "type:security",
    "type:docs",
    "type:chore",
    "upstream",
    "cross-project",
    "needs-decision",
    "needs-hardware",
    "good first issue",
}


def load(path: Path) -> dict:  # type: ignore[type-arg]
    with path.open("rb") as stream:
        return tomllib.load(stream)


def test_organization_templates_are_not_overridden() -> None:
    assert not (ROOT / ".github" / "ISSUE_TEMPLATE").exists()
    assert not (ROOT / ".github" / "pull_request_template.md").exists()


def test_no_backlog_seed_remains_once_the_board_exists() -> None:
    """#53: the seed was applied, then deleted; the issues are the backlog."""
    assert not list(ROOT.glob(".github/project/*.toml"))


def test_project_labels_do_not_redefine_shared_ones() -> None:
    names = [label["name"] for label in load(ROOT / ".github" / "labels.toml")["labels"]]

    assert len(names) == len(set(names))
    assert not set(names) & ORG_LABELS
    assert all(name.startswith("area:") for name in names)
