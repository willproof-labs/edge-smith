"""Tests for edge_smith.results: run records and the JSON Lines result store."""

from __future__ import annotations

import json

import pytest

from edge_smith.errors import PrivacyError
from edge_smith.paths import ProjectPaths
from edge_smith.results.privacy import Redactor, SensitiveTerm, SensitiveTerms
from edge_smith.results.record import RunRecord
from edge_smith.results.store import ResultStore


def make_record(**overrides: object) -> RunRecord:
    values: dict[str, object] = {
        "kind": "speed",
        "machine": "machine-a1b2c3",
        "day": "2026-11-02",
        "model": "gemma4-e2b:Q4_K_M",
        "engine": "cuda",
        "engine_version": "b6990",
        "placement": {"devices": "CUDA0", "n_gpu_layers": 99},
        "metrics": {"pp_tokens_per_s": 812.5, "tg_tokens_per_s": 41.2},
    }
    values.update(overrides)
    return RunRecord(**values)  # type: ignore[arg-type]


def make_store(project: ProjectPaths, *terms: SensitiveTerm) -> ResultStore:
    return ResultStore(project.results_dir, Redactor(SensitiveTerms(list(terms))))


def test_record_round_trips_through_a_dictionary() -> None:
    record = make_record(hardware={"gpu": ["RTX 4060"]}, notes="first run")

    assert RunRecord.from_dict(record.to_dict()) == record


def test_record_rejects_a_precise_timestamp() -> None:
    with pytest.raises(ValueError, match="day"):
        make_record(day="2026-11-02T10:31:00")


def test_records_are_appended_per_kind_and_machine(project: ProjectPaths) -> None:
    store = make_store(project)

    store.append(make_record())
    store.append(make_record(model="gemma4-e2b:Q8_0"))

    path = project.results_dir / "speed" / "machine-a1b2c3.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["model"] for line in lines] == [
        "gemma4-e2b:Q4_K_M",
        "gemma4-e2b:Q8_0",
    ]


def test_records_from_every_machine_are_aggregated(project: ProjectPaths) -> None:
    store = make_store(project)
    store.append(make_record())
    store.append(make_record(machine="machine-phone1"))
    store.append(make_record(kind="fidelity", metrics={"kld": 0.01}))

    assert {record.machine for record in store.records("speed")} == {
        "machine-a1b2c3",
        "machine-phone1",
    }
    assert len(store.records()) == 3


def test_sensitive_strings_are_redacted_before_writing(project: ProjectPaths) -> None:
    store = make_store(project, SensitiveTerm("ALICE-LAPTOP", "<host>"))

    store.append(make_record(notes="measured on ALICE-LAPTOP"))

    assert store.records()[0].notes == "measured on <host>"


def test_unsafe_machine_names_are_refused(project: ProjectPaths) -> None:
    with pytest.raises(PrivacyError):
        make_store(project).append(make_record(machine="../escape"))


def test_identifying_keys_are_masked_inside_records_but_not_the_schema(
    project: ProjectPaths,
) -> None:
    # privacy.toml lists "machine" and "hostname" for third-party reports; the record's own
    # "machine" field holds the alias and must survive.
    redactor = Redactor(SensitiveTerms([]), redact_keys=frozenset({"machine", "hostname"}))
    store = ResultStore(project.results_dir, redactor)

    store.append(make_record(placement={"label": "x", "hostname": "box"}))

    record = store.records()[0]
    assert record.machine == "machine-a1b2c3"
    assert record.placement["hostname"] == "<redacted>"


def test_records_archived_before_the_version_source_existed_still_load() -> None:
    # Lines written before #40 have no engine_version_source: it reads as None.
    line = {
        "kind": "speed",
        "machine": "machine-a1",
        "day": "2026-11-03",
        "model": "model-a:Q4_K_M",
        "engine": "cuda",
        "engine_version": "b11960",
    }

    record = RunRecord.from_dict(line)

    assert record.engine_version_source is None
    assert RunRecord.from_dict(record.to_dict()) == record
