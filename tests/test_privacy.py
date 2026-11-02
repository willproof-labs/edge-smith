"""Tests for edge_smith.results.privacy: nothing identifying may reach published results."""

from __future__ import annotations

import json
from pathlib import Path

from edge_smith.paths import ProjectPaths
from edge_smith.results.privacy import (
    MachineIdentity,
    Redactor,
    SensitiveTerm,
    SensitiveTerms,
    redact_directory,
)
from tests.conftest import write_file

HOME = Path("/home/alice-doe")


def collect(project: ProjectPaths, *extra: SensitiveTerm) -> SensitiveTerms:
    return SensitiveTerms.collect(
        paths=project,
        home=HOME,
        hostname="ALICE-LAPTOP",
        environ={"USER": "alicedoe", "USERDOMAIN": "CORP"},
        extra=extra,
    )


# --- machine alias -----------------------------------------------------------------------
def test_alias_is_random_and_stable(project: ProjectPaths) -> None:
    first = MachineIdentity.load_or_create(project.private_dir, token=lambda: "a1b2c3")
    again = MachineIdentity.load_or_create(project.private_dir, token=lambda: "ffffff")

    assert first.alias == "machine-a1b2c3"
    assert again.alias == first.alias
    assert (project.private_dir / "machine.toml").is_file()


def test_alias_can_be_renamed_by_hand(project: ProjectPaths) -> None:
    write_file(project.private_dir / "machine.toml", 'alias = "lab-laptop"\n')

    assert MachineIdentity.load_or_create(project.private_dir).alias == "lab-laptop"


# --- sensitive terms ---------------------------------------------------------------------
def test_terms_cover_environment_and_deny_list(project: ProjectPaths) -> None:
    write_file(project.private_dir / "denylist.txt", "# comment\n\nAlice Doe\nLyon\n")

    labels = {term.value: term.label for term in collect(project)}

    assert labels["ALICE-LAPTOP"] == "<host>"
    assert labels["alicedoe"] == "<user>"
    assert labels["CORP"] == "<domain>"
    assert labels[str(HOME)] == "<home>"
    assert labels[str(project.root)] == "<repo>"
    assert labels["Alice Doe"] == "<private>"
    assert "# comment" not in labels


def test_terms_are_ordered_longest_first(project: ProjectPaths) -> None:
    values = [term.value for term in collect(project)]

    assert values == sorted(values, key=len, reverse=True)


def test_too_short_terms_are_ignored(project: ProjectPaths) -> None:
    write_file(project.private_dir / "denylist.txt", "ab\n")

    assert "ab" not in {term.value for term in collect(project)}


# --- redaction ---------------------------------------------------------------------------
def test_text_redaction_handles_case_and_path_styles(project: ProjectPaths) -> None:
    terms = SensitiveTerms(
        [SensitiveTerm(r"C:\Users\alicedoe", "<home>"), SensitiveTerm("alicedoe", "<user>")]
    )
    redactor = Redactor(terms)

    text = r"model at c:\users\ALICEDOE\m.gguf, C:/Users/alicedoe/x and C:\\Users\\alicedoe\\y"

    assert redactor.text(text) == r"model at <home>\m.gguf, <home>/x and <home>\\y"


def test_word_like_terms_only_match_whole_words() -> None:
    redactor = Redactor(SensitiveTerms([SensitiveTerm("anna", "<user>")]))

    assert redactor.text("anna ran Savannah") == "<user> ran Savannah"


def test_data_redaction_masks_keys_and_nested_strings() -> None:
    redactor = Redactor(
        SensitiveTerms([SensitiveTerm("ALICE-LAPTOP", "<host>")]),
        redact_keys=frozenset({"hostname", "pretty_env_info"}),
    )
    data = {
        "hostname": "anything",
        "config": {"Pretty_Env_Info": "torch on ALICE-LAPTOP", "batch": 8},
        "log": ["ran on alice-laptop"],
    }

    assert redactor.data(data) == {
        "hostname": "<redacted>",
        "config": {"Pretty_Env_Info": "<redacted>", "batch": 8},
        "log": ["ran on <host>"],
    }


def test_leaks_report_labels_not_secret_values() -> None:
    redactor = Redactor(SensitiveTerms([SensitiveTerm("ALICE-LAPTOP", "<host>")]))

    assert redactor.leaks("built on alice-laptop") == ["<host>"]
    assert redactor.leaks("clean text") == []


def test_redact_directory_cleans_json_and_text_files(tmp_path: Path) -> None:
    redactor = Redactor(
        SensitiveTerms([SensitiveTerm("ALICE-LAPTOP", "<host>")]),
        redact_keys=frozenset({"hostname"}),
    )
    write_file(tmp_path / "out" / "results.json", json.dumps({"hostname": "ALICE-LAPTOP"}))
    write_file(tmp_path / "out" / "log.txt", "host=ALICE-LAPTOP\n")
    write_file(tmp_path / "out" / "weights.gguf", b"\x00ALICE-LAPTOP")

    changed = redact_directory(tmp_path / "out", redactor)

    assert sorted(path.name for path in changed) == ["log.txt", "results.json"]
    assert json.loads((tmp_path / "out" / "results.json").read_text()) == {
        "hostname": "<redacted>"
    }
    assert (tmp_path / "out" / "log.txt").read_text() == "host=<host>\n"
    assert (tmp_path / "out" / "weights.gguf").read_bytes() == b"\x00ALICE-LAPTOP"


def test_redaction_is_idempotent_even_when_a_term_equals_its_label() -> None:
    redactor = Redactor(SensitiveTerms([SensitiveTerm("user", "<user>")]))

    once = redactor.text("user logged in")

    assert once == "<user> logged in"
    assert redactor.text(once) == once
    assert redactor.leaks(once) == []


def test_generic_account_and_host_names_are_not_sensitive(project: ProjectPaths) -> None:
    # Default names identify nobody, and as whole words ("root", "user") they would make
    # the commit guard refuse ordinary documentation.
    terms = SensitiveTerms.collect(
        paths=project, home=HOME, hostname="localhost", environ={"USER": "root"}
    )

    values = {term.value for term in terms}
    assert "root" not in values
    assert "localhost" not in values
