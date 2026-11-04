"""Tests for edge_smith.results.archive: measure locally, publish deliberately (#36)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from edge_smith.config import DEFAULT_ARCHIVE, ResultsSettings, load_results_settings
from edge_smith.errors import ConfigError, PrivacyError
from edge_smith.results.archive import (
    ARCHIVE_VARIABLE,
    FORMAT_FILE,
    FORMAT_VERSION,
    ResultArchive,
    resolve_archive,
)
from edge_smith.results.privacy import Redactor, SensitiveTerm, SensitiveTerms
from edge_smith.results.record import RunRecord
from tests.conftest import write_file

REDACTOR = Redactor(SensitiveTerms([SensitiveTerm("ALICE-LAPTOP", "<host>")]))


def speed_line(model: str, generation: float) -> str:
    """One line exactly as edge-smith writes it: built from a real RunRecord."""
    record = RunRecord(
        kind="speed",
        machine="machine-a1",
        day="2026-11-04",
        model=model,
        engine="cuda",
        engine_version="b11960",
        placement={"label": "default"},
        metrics={"pp_tokens_per_s": 2400.0, "tg_tokens_per_s": generation},
    )
    return json.dumps(record.to_dict(), ensure_ascii=False)


SPEED_1 = speed_line("model-a:Q4_K_M", 51.0)
SPEED_2 = speed_line("model-a:Q8_0", 30.0)


@pytest.fixture
def results(tmp_path: Path) -> Path:
    root = tmp_path / "edge-smith" / "results"
    write_file(root / "speed" / "machine-a1.jsonl", SPEED_1 + "\n")
    write_file(root / "hardware" / "machine-a1.json", '{"alias": "machine-a1"}\n')
    write_file(root / "REPORT.md", "# local report\n")
    return root


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    directory = tmp_path / "edge-smith-results"
    directory.mkdir()
    return directory


# --- where the archive is -------------------------------------------------------------------
def test_the_default_archive_is_a_sibling_of_the_project(tmp_path: Path) -> None:
    root = tmp_path / "edge-smith"

    assert resolve_archive(root, ResultsSettings(), {}) == (tmp_path / "edge-smith-results")
    assert DEFAULT_ARCHIVE == "../edge-smith-results"


def test_the_environment_variable_overrides_the_default(tmp_path: Path) -> None:
    elsewhere = tmp_path / "shared" / "lab-results"

    found = resolve_archive(
        tmp_path / "edge-smith", ResultsSettings(), {ARCHIVE_VARIABLE: str(elsewhere)}
    )

    assert found == elsewhere


def test_the_versioned_setting_is_read_from_results_toml(tmp_path: Path) -> None:
    path = write_file(tmp_path / "results.toml", 'archive = "../lab-archive"\n')

    assert load_results_settings(path).archive == "../lab-archive"
    assert load_results_settings(tmp_path / "missing.toml").archive == DEFAULT_ARCHIVE


def test_the_lab_configuration_keeps_a_relative_default() -> None:
    from tests.conftest import REPO_ROOT

    archive = load_results_settings(REPO_ROOT / "config" / "results.toml").archive

    assert not Path(archive).is_absolute()
    assert ":" not in archive  # no Windows drive letter: an absolute path can name the user


# --- publishing ----------------------------------------------------------------------------
def test_publish_copies_results_and_marks_the_archive_format(results: Path, archive: Path) -> None:
    summary = ResultArchive(archive, REDACTOR).publish(results)

    assert (summary.files, summary.new_records) == (2, 1)
    assert (archive / "speed" / "machine-a1.jsonl").read_text(encoding="utf-8") == SPEED_1 + "\n"
    assert (archive / "hardware" / "machine-a1.json").is_file()
    assert not (
        archive / "REPORT.md"
    ).exists()  # the report is rebuilt from the archive, not copied
    marker = json.loads((archive / FORMAT_FILE).read_text(encoding="utf-8"))
    assert marker["format"] == FORMAT_VERSION


def test_publishing_again_adds_only_new_records(results: Path, archive: Path) -> None:
    publisher = ResultArchive(archive, REDACTOR)
    publisher.publish(results)
    with (results / "speed" / "machine-a1.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(SPEED_2 + "\n")

    summary = publisher.publish(results)

    lines = (archive / "speed" / "machine-a1.jsonl").read_text(encoding="utf-8").splitlines()
    assert lines == [SPEED_1, SPEED_2]
    assert summary.new_records == 1


def test_a_dry_run_changes_nothing(results: Path, archive: Path) -> None:
    summary = ResultArchive(archive, REDACTOR).publish(results, dry_run=True)

    assert summary.new_records == 1
    assert list(archive.iterdir()) == []


def test_a_missing_archive_is_not_created_silently(results: Path, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=ARCHIVE_VARIABLE):
        ResultArchive(tmp_path / "typo", REDACTOR).publish(results)


def test_private_information_stops_the_publication(results: Path, archive: Path) -> None:
    write_file(results / "speed" / "machine-a1.jsonl", '{"notes": "built on ALICE-LAPTOP"}\n')

    with pytest.raises(PrivacyError) as error:
        ResultArchive(archive, REDACTOR).publish(results)

    assert "speed/machine-a1.jsonl" in str(error.value)
    assert "<host>" in str(error.value)
    assert "ALICE-LAPTOP" not in str(error.value)
    assert list(archive.iterdir()) == []


def test_an_archive_in_another_format_is_refused(results: Path, archive: Path) -> None:
    write_file(archive / FORMAT_FILE, json.dumps({"format": FORMAT_VERSION + 1}))

    with pytest.raises(ConfigError, match="format"):
        ResultArchive(archive, REDACTOR).publish(results)
