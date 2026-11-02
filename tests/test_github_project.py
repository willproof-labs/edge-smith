"""Tests for the GitHub project files of edge-smith.

Issue forms, the pull request template and the contribution rules come from the
organization (willproof-labs/.github); this repository only keeps what is its own.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKLOG = ROOT / ".github" / "project" / "backlog.toml"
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


def test_backlog_issues_use_existing_milestones_and_labels() -> None:
    backlog = load(BACKLOG)
    project_labels = {label["name"] for label in load(ROOT / ".github" / "labels.toml")["labels"]}
    milestones = {milestone["title"] for milestone in backlog["milestones"]}
    titles = [issue["title"] for issue in backlog["issues"]]

    assert len(titles) == len(set(titles))
    for issue in backlog["issues"]:
        assert issue["milestone"] in milestones, issue["title"]
        assert set(issue["labels"]) <= ORG_LABELS | project_labels, issue["title"]


def test_project_labels_do_not_redefine_shared_ones() -> None:
    names = [label["name"] for label in load(ROOT / ".github" / "labels.toml")["labels"]]

    assert len(names) == len(set(names))
    assert not set(names) & ORG_LABELS
    assert all(name.startswith("area:") for name in names)


def test_the_strategy_steps_are_planned() -> None:
    backlog = load(BACKLOG)
    titles = " ".join(issue["title"] for issue in backlog["issues"]).lower()

    for step in ("local program engine", "task evaluation suites", "energy"):
        assert step in titles, step
    assert any("Phase 2 - Task quality" in m["title"] for m in backlog["milestones"])
