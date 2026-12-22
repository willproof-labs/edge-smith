"""Tests for the GitHub project files of edge-smith.

Issue forms, the pull request template and the contribution rules come from the
organization (willproof-labs/.github); this repository only keeps what is its own.
"""

from __future__ import annotations

import re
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


def test_the_licence_file_is_the_one_declared_in_pyproject() -> None:
    """#26: a public repository needs its licence text, Apache-2.0 as decided."""
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")

    assert load(ROOT / "pyproject.toml")["project"]["license"] == "Apache-2.0"
    assert "Apache License" in text
    assert "Version 2.0, January 2004" in text
    assert "END OF TERMS AND CONDITIONS" in text


DOCS_WITH_CLONE = ["README.md", "README.fr.md", "docs/en/GUIDE.md", "docs/fr/GUIDE.md"]


def test_the_docs_clone_the_organization_repository() -> None:
    """#26: once public, readers clone willproof-labs/edge-smith, not a placeholder."""
    for name in DOCS_WITH_CLONE:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "git clone https://github.com/willproof-labs/edge-smith.git" in text, name
        assert "poetry lock\n" not in text, f"{name}: poetry.lock is versioned"


def test_no_placeholder_account_is_left_in_the_repository() -> None:
    """#26, review finding 7: the Ansible defaults kept YOUR-ACCOUNT too."""
    skipped = {".git", ".venv", "engines", "models", "datasets", "results", "private"}
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in ROOT.rglob("*")
        if path.suffix in {".md", ".yml", ".yaml", ".toml", ".py"}
        and not skipped & set(path.relative_to(ROOT).parts)
        and path.name != "test_github_project.py"
        and "YOUR-ACCOUNT" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_the_security_guide_lists_every_audit_check() -> None:
    """#26, review finding 10: "pinned versions" was missing from the table."""
    source = (ROOT / "src" / "edge_smith" / "security" / "audit.py").read_text(encoding="utf-8")
    checks = set(re.findall(r'name = "([^"]+)"', source))
    for language in ("en", "fr"):
        table = (ROOT / "docs" / language / "SECURITY.md").read_text(encoding="utf-8")
        rows = {line.split("|")[1].strip() for line in table.splitlines() if line.startswith("| ")}
        listed = {re.sub(r" \(`--deep`\)$", "", row) for row in rows}
        assert checks <= listed, (language, sorted(checks - listed))


def test_both_readmes_show_their_badges() -> None:
    for name in ("README.md", "README.fr.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "<!-- Badges" not in text, name
        assert "actions/workflows/ci.yml/badge.svg" in text, name


def test_both_readmes_point_to_the_verifiable_release() -> None:
    """A visitor finds the published release and how to check where it comes from."""
    for name in ("README.md", "README.fr.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "https://github.com/willproof-labs/edge-smith/releases" in text, name
        assert "gh attestation verify" in text, name
        assert "Python 3.11" in text, name  # prerequisites before the quick start


def test_the_ruleset_is_created_at_the_switch() -> None:
    """GitHub Free has no rulesets for private repositories: it comes right after the switch."""
    for language, before, switch in (
        ("en", "Before", "At the switch"),
        ("fr", "Avant", "Au passage"),
    ):
        text = (ROOT / "docs" / language / "DEVELOPMENT.md").read_text(encoding="utf-8")
        checklist = text[text.index(f"\n{before}\n") :]
        ruleset = checklist.index("by a ruleset" if language == "en" else "par un ruleset")
        assert checklist.index(f"\n{switch}\n") < ruleset, language
