"""Create the GitHub labels, milestones, issues and project board of edge-smith.

The backlog lives in ``.github/project/backlog.toml``, versioned with the code. This script
turns it into GitHub objects with the official ``gh`` command line. It is idempotent: what
already exists (same label name, milestone title or issue title) is left alone.

By default nothing is changed: the script prints the commands it would run. Add
``--apply`` to run them. ``gh`` must be authenticated with the ``project`` scope::

    gh auth login
    gh auth refresh -s project
    poetry run python scripts/bootstrap_github_project.py --repo OWNER/edge-smith
    poetry run python scripts/bootstrap_github_project.py --repo OWNER/edge-smith --apply
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from edge_smith.process import CommandRunner, SubprocessRunner

DEFAULT_BACKLOG = Path(__file__).resolve().parents[1] / ".github" / "project" / "backlog.toml"


# ---------------------------------------------------------------------------
# Backlog file
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Label:
    """An issue label."""

    name: str
    color: str
    description: str


@dataclass(frozen=True)
class Milestone:
    """A milestone (one per phase of the project)."""

    title: str
    description: str


@dataclass(frozen=True)
class Issue:
    """An issue to create."""

    title: str
    body: str
    labels: tuple[str, ...]
    milestone: str


@dataclass(frozen=True)
class Backlog:
    """Everything the project board starts with."""

    labels: tuple[Label, ...]
    milestones: tuple[Milestone, ...]
    issues: tuple[Issue, ...]

    @classmethod
    def load(cls, path: Path) -> Backlog:
        """Read a backlog TOML file."""
        with path.open("rb") as stream:
            data: dict[str, Any] = tomllib.load(stream)
        return cls(
            labels=tuple(Label(**item) for item in data.get("labels", [])),
            milestones=tuple(Milestone(**item) for item in data.get("milestones", [])),
            issues=tuple(
                Issue(
                    title=item["title"],
                    body=item["body"].strip(),
                    labels=tuple(item.get("labels", [])),
                    milestone=item["milestone"],
                )
                for item in data.get("issues", [])
            ),
        )


# ---------------------------------------------------------------------------
# GitHub operations through gh
# ---------------------------------------------------------------------------
class ProjectBootstrap:
    """Create (or plan) the GitHub objects of a backlog.

    Args:
        runner: Runs ``gh``.
        repo: ``owner/name`` of the repository.
        project_title: Title of the GitHub project (board).
        out: Prints one line.
    """

    def __init__(
        self, runner: CommandRunner, repo: str, project_title: str, out: Callable[[str], None]
    ) -> None:
        """Store the target."""
        self._runner = runner
        self._repo = repo
        self._owner = repo.split("/", 1)[0]
        self._title = project_title
        self._out = out

    def _gh(self, *args: str) -> str:
        return self._runner.run(["gh", *args], timeout=120).check().stdout

    def _json(self, *args: str) -> Any:
        return json.loads(self._gh(*args) or "null")

    # --- plan --------------------------------------------------------------------------
    def label_command(self, label: Label) -> list[str]:
        """``gh`` arguments that create or update a label."""
        return [
            "label",
            "create",
            label.name,
            "--repo",
            self._repo,
            "--color",
            label.color,
            "--description",
            label.description,
            "--force",
        ]

    def milestone_command(self, milestone: Milestone) -> list[str]:
        """``gh`` arguments that create a milestone."""
        return [
            "api",
            "--method",
            "POST",
            f"repos/{self._repo}/milestones",
            "-f",
            f"title={milestone.title}",
            "-f",
            f"description={milestone.description}",
        ]

    def issue_command(self, issue: Issue) -> list[str]:
        """``gh`` arguments that create an issue."""
        labels = [item for label in issue.labels for item in ("--label", label)]
        return [
            "issue",
            "create",
            "--repo",
            self._repo,
            "--title",
            issue.title,
            "--body",
            issue.body,
            "--milestone",
            issue.milestone,
            *labels,
        ]

    def _print_plan(self, backlog: Backlog) -> None:
        self._out("Dry run: nothing is changed. Add --apply to run these commands.")
        commands = [
            *(self.label_command(label) for label in backlog.labels),
            *(self.milestone_command(milestone) for milestone in backlog.milestones),
            ["project", "create", "--owner", self._owner, "--title", self._title],
            *(self.issue_command(issue) for issue in backlog.issues),
        ]
        for command in commands:
            self._out(shlex.join(["gh", *command]))

    # --- apply -------------------------------------------------------------------------
    def _existing_milestones(self) -> set[str]:
        items = self._json("api", f"repos/{self._repo}/milestones?state=all&per_page=100")
        return {item["title"] for item in items or []}

    def _existing_issues(self) -> set[str]:
        items = self._json(
            "issue",
            "list",
            "--repo",
            self._repo,
            "--state",
            "all",
            "--limit",
            "1000",
            "--json",
            "title",
        )
        return {item["title"] for item in items or []}

    def _project_number(self) -> str:
        listing = self._json("project", "list", "--owner", self._owner, "--format", "json")
        for project in (listing or {}).get("projects", []):
            if project.get("title") == self._title:
                return str(project["number"])
        created = self._json(
            "project", "create", "--owner", self._owner, "--title", self._title, "--format", "json"
        )
        self._out(f"project created: {self._title}")
        return str(created["number"])

    def _apply(self, backlog: Backlog) -> None:
        for label in backlog.labels:
            self._gh(*self.label_command(label))
        self._out(f"{len(backlog.labels)} labels created or updated")
        milestones = self._existing_milestones()
        for milestone in backlog.milestones:
            if milestone.title not in milestones:
                self._gh(*self.milestone_command(milestone))
                self._out(f"milestone created: {milestone.title}")
        number = self._project_number()
        issues = self._existing_issues()
        for issue in backlog.issues:
            if issue.title in issues:
                self._out(f"issue exists, skipped: {issue.title}")
                continue
            url = self._gh(*self.issue_command(issue)).strip()
            self._gh("project", "item-add", number, "--owner", self._owner, "--url", url)
            self._out(f"issue created: {issue.title}")

    def run(self, backlog: Backlog, apply: bool) -> int:
        """Print the plan, or apply it; return an exit code."""
        if apply:
            self._apply(backlog)
        else:
            self._print_plan(backlog)
        return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--repo", required=True, help="owner/name of the GitHub repository")
    parser.add_argument("--project-title", default="edge-smith", help="title of the board")
    parser.add_argument("--backlog", type=Path, default=DEFAULT_BACKLOG)
    parser.add_argument("--apply", action="store_true", help="really create the objects")
    args = parser.parse_args(argv)
    bootstrap = ProjectBootstrap(SubprocessRunner(), args.repo, args.project_title, print)
    return bootstrap.run(Backlog.load(args.backlog), apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
