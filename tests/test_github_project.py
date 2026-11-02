"""Tests for the GitHub project set-up: backlog file, templates and the bootstrap script."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from edge_smith.process import CommandResult
from scripts.bootstrap_github_project import Backlog, ProjectBootstrap
from tests.fakes import FakeRunner, ok

ROOT = Path(__file__).resolve().parents[1]
BACKLOG = ROOT / ".github" / "project" / "backlog.toml"


def test_backlog_is_consistent() -> None:
    backlog = Backlog.load(BACKLOG)
    labels = {label.name for label in backlog.labels}
    milestones = {milestone.title for milestone in backlog.milestones}

    assert len(labels) == len(backlog.labels)
    assert len({issue.title for issue in backlog.issues}) == len(backlog.issues)
    for issue in backlog.issues:
        assert issue.milestone in milestones, issue.title
        assert set(issue.labels) <= labels, issue.title


def test_issue_templates_are_valid_forms() -> None:
    yaml = pytest.importorskip("yaml")
    templates = sorted((ROOT / ".github" / "ISSUE_TEMPLATE").glob("*.yml"))
    names = {path.name for path in templates}

    assert names >= {"bug.yml", "feature.yml", "experiment.yml", "config.yml"}
    for path in templates:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if path.name != "config.yml":
            assert data["name"] and data["body"], path.name
    assert (ROOT / ".github" / "pull_request_template.md").is_file()


def small_backlog(tmp_path: Path) -> Backlog:
    path = tmp_path / "backlog.toml"
    path.write_text(
        '[[labels]]\nname = "type:bug"\ncolor = "d73a4a"\ndescription = "Something is broken"\n'
        '[[milestones]]\ntitle = "Phase 1"\ndescription = "Native core"\n'
        '[[issues]]\ntitle = "First"\nbody = "Do it"\nlabels = ["type:bug"]\n'
        'milestone = "Phase 1"\n'
        '[[issues]]\ntitle = "Second"\nbody = "Then this"\nlabels = []\n'
        'milestone = "Phase 1"\n',
        encoding="utf-8",
    )
    return Backlog.load(path)


def test_dry_run_prints_the_plan_and_runs_nothing(tmp_path: Path) -> None:
    runner = FakeRunner()
    lines: list[str] = []

    ProjectBootstrap(runner, "me/edge-smith", "edge-smith", lines.append).run(
        small_backlog(tmp_path), apply=False
    )

    assert runner.calls == []
    plan = "\n".join(lines)
    assert "gh label create type:bug" in plan
    assert "gh issue create" in plan and "First" in plan
    assert "gh project create" in plan


def test_apply_creates_missing_items_and_skips_existing_ones(tmp_path: Path) -> None:
    def gh(args: Sequence[str]) -> CommandResult:
        command = list(args[1:3])
        if command == ["issue", "list"]:
            return ok(json.dumps([{"title": "First"}]))
        if command == ["api", "repos/me/edge-smith/milestones?state=all&per_page=100"]:
            return ok(json.dumps([]))
        if command == ["project", "list"]:
            return ok(json.dumps({"projects": []}))
        if command == ["project", "create"]:
            return ok(json.dumps({"number": 7}))
        if command == ["issue", "create"]:
            return ok("https://github.com/me/edge-smith/issues/2\n")
        return ok()

    runner = FakeRunner({"gh": gh})

    ProjectBootstrap(runner, "me/edge-smith", "edge-smith", lambda line: None).run(
        small_backlog(tmp_path), apply=True
    )

    created = [call for call in runner.calls if call[1:3] == ["issue", "create"]]
    assert len(created) == 1
    assert created[0][created[0].index("--title") + 1] == "Second"
    assert [
        "gh",
        "project",
        "item-add",
        "7",
        "--owner",
        "me",
        "--url",
        "https://github.com/me/edge-smith/issues/2",
    ] in runner.calls
    assert any(call[1:3] == ["label", "create"] for call in runner.calls)
