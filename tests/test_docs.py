"""Tests for the documentation: English and French versions must stay in sync.

The translations are written by people, so the test cannot check the wording. It checks
what a stale translation always gets wrong: the same pages exist in both languages, with
the same structure (headings), the same commands (code blocks) and the same links, and
every command of the CLI is documented in both guides.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

from edge_smith.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
EN, FR = ROOT / "docs" / "en", ROOT / "docs" / "fr"
ROOT_PAIRS = [("README.md", "README.fr.md"), ("CONTRIBUTING.md", "CONTRIBUTING.fr.md")]
REQUIRED_PAGES = {
    "GUIDE.md",
    "ARCHITECTURE.md",
    "SECURITY.md",
    "DEVELOPMENT.md",
    "DEPLOYMENT.md",
    "UPGRADES.md",
}

_HEADING = re.compile(r"^(#{1,6}) ", re.MULTILINE)
_FENCE = re.compile(r"^```(\w*)\n(.*?)^```", re.MULTILINE | re.DOTALL)
_LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


def pairs() -> list[tuple[Path, Path]]:
    pages = [(EN / name, FR / name) for name in sorted(p.name for p in EN.glob("*.md"))]
    return pages + [(ROOT / en, ROOT / fr) for en, fr in ROOT_PAIRS]


def headings(text: str) -> list[int]:
    return [len(level) for level in _HEADING.findall(_FENCE.sub("", text))]


def code_blocks(text: str) -> list[tuple[str, str]]:
    """Language tag and commands of each fenced block (comments may be translated)."""
    blocks = []
    for language, body in _FENCE.findall(text):
        commands = [
            line
            for line in body.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        blocks.append((language, "\n".join(commands)))
    return blocks


def links(text: str) -> list[str]:
    targets = [target for target in _LINK.findall(text) if "://" not in target]
    # A page links to the other language with the same file name: normalise it away.
    return sorted(
        re.sub(r"(/|^)(en|fr)/", r"\1LANG/", t).replace(".fr.md", ".md") for t in targets
    )


def test_both_languages_have_the_same_pages() -> None:
    assert {p.name for p in EN.glob("*.md")} == {p.name for p in FR.glob("*.md")}
    assert {p.name for p in EN.glob("*.md")} >= REQUIRED_PAGES


@pytest.mark.parametrize(("english", "french"), pairs(), ids=lambda p: p.name)
def test_translations_have_the_same_structure(english: Path, french: Path) -> None:
    en, fr = english.read_text(encoding="utf-8"), french.read_text(encoding="utf-8")

    assert headings(en) == headings(fr), "headings differ: a section was added on one side"
    assert code_blocks(en) == code_blocks(fr), "commands differ between the two languages"
    assert links(en) == links(fr), "links differ between the two languages"


@pytest.mark.parametrize(("english", "french"), pairs(), ids=lambda p: p.name)
def test_each_page_links_to_its_translation(english: Path, french: Path) -> None:
    en, fr = english.read_text(encoding="utf-8"), french.read_text(encoding="utf-8")

    assert french.name in en.split("\n", 3)[2] or f"fr/{french.name}" in en.split("\n", 3)[2]
    assert english.name in fr.split("\n", 3)[2]


@pytest.mark.parametrize(
    "page",
    [*EN.glob("*.md"), *FR.glob("*.md"), *(ROOT / n for pair in ROOT_PAIRS for n in pair)],
    ids=lambda p: f"{p.parent.name}/{p.name}",
)
def test_relative_links_point_to_existing_files(page: Path) -> None:
    for target in _LINK.findall(page.read_text(encoding="utf-8")):
        if "://" not in target and not target.startswith("mailto:"):
            assert (page.parent / target).exists(), f"{page.name}: broken link {target}"


def test_every_cli_command_is_documented_in_both_guides() -> None:
    parser = build_parser()
    subparsers = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    commands = sorted(subparsers.choices)
    for guide in (EN / "GUIDE.md", FR / "GUIDE.md"):
        text = guide.read_text(encoding="utf-8")
        missing = [name for name in commands if f"edge-smith {name}" not in text]
        assert not missing, f"{guide.parent.name}/GUIDE.md does not mention: {missing}"


def test_large_data_directories_are_ignored_only_at_the_root() -> None:
    # Regression: an unanchored "models/" also ignored src/edge_smith/models/.
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for name in ("engines", "models", "datasets", "results"):
        assert f"/{name}/" in rules
        assert f"{name}/" not in rules


def test_the_results_archive_is_documented_in_both_languages() -> None:
    for page in (EN / "GUIDE.md", FR / "GUIDE.md"):
        text = page.read_text(encoding="utf-8")
        assert "EDGE_SMITH_RESULTS_ARCHIVE" in text, page
        assert "edge-smith results publish" in text, page
    for page in (EN / "ARCHIVE.md", FR / "ARCHIVE.md"):
        assert "edge-smith-archive.json" in page.read_text(encoding="utf-8"), page
