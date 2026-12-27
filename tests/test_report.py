"""Tests for edge_smith.report: the Markdown summary of every published result."""

from __future__ import annotations

import re
from typing import Any

import pytest

from edge_smith.paths import ProjectPaths
from edge_smith.report.markdown import MarkdownReport
from edge_smith.results.privacy import Redactor, SensitiveTerms
from edge_smith.results.record import RunRecord
from edge_smith.results.store import ResultStore

Q4, Q8 = "gemma4-e2b:Q4_K_M", "gemma4-e2b:Q8_0"
SPEED_RUN = {"label": "default", "n_gpu_layers": 99, "prompt": 512, "generate": 128}
TRADE_OFF = "Speed / fidelity trade-off"
#: A fidelity record made before #80: nothing says which devices it used.
FIDELITY_RUN = {"reference": Q8, "dataset": "wikitext-2", "context": 512, "chunks": 20}


def record(kind: str, model: str, metrics: dict[str, float | None], **extra: object) -> RunRecord:
    return RunRecord(
        kind=kind,
        machine=str(extra.get("machine", "machine-a1b2c3")),
        day=str(extra.get("day", "2026-11-02")),
        model=model,
        engine=str(extra.get("engine", "cuda")),
        engine_version=str(extra.get("engine_version", "b6990")),
        placement=dict(extra.get("placement", SPEED_RUN)),  # type: ignore[call-overload]
        metrics=metrics,
    )


def speed(tg: float, model: str = Q4, **extra: Any) -> RunRecord:
    """A speed record; ``run`` holds the placement options that differ from the default."""
    run = {**SPEED_RUN, **extra.pop("run", {})}
    return record("speed", model, {"tg_tokens_per_s": tg}, placement=run, **extra)


def fidelity(kld: float, model: str = Q4, **extra: Any) -> RunRecord:
    """A fidelity record; ``run`` holds the placement options it kept, if any."""
    run = {**FIDELITY_RUN, **extra.pop("run", {})}
    return record("fidelity", model, {"kld": kld}, placement=run, **extra)


def table(project: ProjectPaths, title: str, *records: RunRecord) -> list[dict[str, str]]:
    """Publish the records and return one table of the report, one dictionary per row."""
    store = ResultStore(project.results_dir, Redactor(SensitiveTerms([])))
    for item in records:
        store.append(item)
    text = MarkdownReport(store).render()
    if f"## {title}\n" not in text:
        return []
    section = text.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    cells = [[cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]] for line in lines]
    return [dict(zip(cells[0], row, strict=True)) for row in cells[2:]]


def fill(project: ProjectPaths) -> ResultStore:
    store = ResultStore(project.results_dir, Redactor(SensitiveTerms([])))
    store.append(
        record("speed", "gemma4-e2b:Q4_K_M", {"pp_tokens_per_s": 800, "tg_tokens_per_s": 45})
    )
    store.append(
        record("speed", "gemma4-e2b:Q8_0", {"pp_tokens_per_s": 700, "tg_tokens_per_s": 30})
    )
    store.append(
        record("speed", "gemma4-e2b:Q4_K_M", {"tg_tokens_per_s": 22}, machine="machine-phone1")
    )
    store.append(
        record(
            "fidelity",
            "gemma4-e2b:Q4_K_M",
            {"ppl": 15.1, "kld": 0.0218, "same_top_p": 94.5},
            placement={"reference": "gemma4-e2b:Q8_0"},
        )
    )
    return store


def test_report_has_one_section_per_measurement_kind(project: ProjectPaths) -> None:
    text = MarkdownReport(fill(project)).render()

    assert "## Speed" in text
    assert "## Fidelity" in text
    assert "## Speed / fidelity trade-off" in text
    assert "| machine-phone1 |" in text
    assert "0.0218" in text


# --- which records are merged (#80) --------------------------------------------------------
def test_two_devices_give_two_speed_rows(project: ProjectPaths) -> None:
    """#80: the run on the integrated GPU used to hide the one on the NVIDIA GPU."""
    rows = table(
        project,
        "Speed",
        speed(51.65, engine="vulkan", run={"devices": ["Vulkan1"]}),
        speed(18.45, engine="vulkan", run={"devices": ["Vulkan0"]}),
    )

    assert [(row["placement"], row["generation t/s"]) for row in rows] == [
        ("Vulkan1, ngl 99", "51.65"),
        ("Vulkan0, ngl 99", "18.45"),
    ]


def test_two_builds_give_two_speed_rows(project: ProjectPaths) -> None:
    """#80: #76 compares two llama.cpp builds, so the report must show both."""
    rows = table(
        project,
        "Speed",
        speed(50.5, engine_version="b11960"),
        speed(49.0, engine_version="b13549"),
    )

    assert [(row["version"], row["generation t/s"]) for row in rows] == [
        ("b11960", "50.5"),
        ("b13549", "49"),
    ]


def test_measuring_again_replaces_the_row(project: ProjectPaths) -> None:
    rows = table(
        project,
        "Speed",
        speed(51.0, day="2026-11-14", run={"tensor_split": [3, 1]}),
        speed(50.5, day="2026-11-19", run={"tensor_split": [3.0, 1.0]}),
    )

    assert [(row["day"], row["generation t/s"]) for row in rows] == [("2026-11-19", "50.5")]


@pytest.mark.parametrize(
    "other",
    [
        {"machine": "machine-phone1"},
        {"engine": "cpu"},
        {"engine_version": "b7001"},
        {"run": {"reference": "gemma4-e2b:F16"}},
        {"run": {"dataset": "french"}},
        {"run": {"context": 1024}},
        {"run": {"chunks": 40}},
        {"run": {"devices": ["Vulkan1"], "n_gpu_layers": 99}},
    ],
)
def test_distinct_fidelity_runs_are_all_shown(
    project: ProjectPaths, other: dict[str, Any]
) -> None:
    """#80: only the model and the reference used to tell two fidelity records apart."""
    rows = table(project, "Fidelity", fidelity(0.179), fidelity(0.186, **other))

    assert sorted(row["mean KLD"] for row in rows) == ["0.179", "0.186"]


def test_unknown_builds_are_never_merged(project: ProjectPaths) -> None:
    """Two builds without a version may differ, as in #58."""
    records = [speed(50.0, engine_version="unknown"), speed(40.0, engine_version="unknown")]

    assert len(table(project, "Speed", *records)) == 2


# --- what a row says (#80) -----------------------------------------------------------------
@pytest.mark.parametrize(
    ("run", "expected"),
    [
        ({}, "default devices, ngl 99"),
        ({"devices": ["none"], "n_gpu_layers": 0, "threads": 8}, "none, ngl 0, t 8"),
        (
            {"label": "split", "devices": ["Vulkan1", "Vulkan0"], "tensor_split": [3, 1]},
            "split: Vulkan1/Vulkan0, ngl 99, ts 3/1",
        ),
        (
            {"override_tensor": ["ffn_(up|down)=CPU"]},
            r"default devices, ngl 99, ot ffn_(up\|down)=CPU",
        ),
    ],
)
def test_placement_shows_devices_and_options(
    project: ProjectPaths, run: dict[str, Any], expected: str
) -> None:
    rows = table(project, "Speed", speed(50.0, run=run))

    assert rows[0]["placement"] == expected


def test_rows_show_prompt_and_generated_tokens(project: ProjectPaths) -> None:
    """Two runs that differ only by their prompt length must not look the same."""
    records = [speed(50.0), speed(49.0, run={"prompt": 256})]

    for title in ("Speed", TRADE_OFF):
        rows = table(project, title, *records, fidelity(0.186))
        assert [row["tokens"] for row in rows] == ["512 + 128", "256 + 128"]


def test_report_hides_the_rpc_addresses(project: ProjectPaths) -> None:
    """A report is made to be shared; the address of another machine is not."""
    rows = table(project, "Speed", speed(50.0, run={"rpc": ["192.0.2.7:50052"]}))

    assert rows[0]["placement"] == "default devices, ngl 99, 1 RPC server(s)"


def test_old_fidelity_has_no_placement(project: ProjectPaths) -> None:
    """Records made before #80 do not say which devices they used: neither does the report."""
    assert table(project, "Fidelity", fidelity(0.179))[0]["placement"] == "–"


# --- speed / fidelity trade-off (#80) ------------------------------------------------------
def test_trade_off_pairs_the_same_engine(project: ProjectPaths) -> None:
    """#80: a CUDA speed must not borrow the fidelity measured on the CPU."""
    rows = table(
        project,
        TRADE_OFF,
        speed(26.0, engine="cuda"),
        speed(9.0, engine="cpu"),
        fidelity(0.098, engine="cpu"),
    )

    assert [(row["engine"], row["mean KLD"], row["Pareto"]) for row in rows] == [
        ("cuda", "–", ""),
        ("cpu", "0.098", "★"),
    ]


@pytest.mark.parametrize("other", [{"machine": "machine-phone1"}, {"engine_version": "b7001"}])
def test_trade_off_pairs_same_machine_and_build(
    project: ProjectPaths, other: dict[str, Any]
) -> None:
    rows = table(project, TRADE_OFF, speed(50.0), speed(22.0, **other), fidelity(0.186))

    assert sorted((row["generation t/s"], row["mean KLD"]) for row in rows) == [
        ("22", "–"),
        ("50", "0.186"),
    ]


def test_trade_off_pairs_the_same_devices(project: ProjectPaths) -> None:
    """Given one fidelity per Vulkan GPU, each speed gets the one of its own GPU."""
    first = {"devices": ["Vulkan0"], "n_gpu_layers": 99}
    second = {"devices": ["Vulkan1"], "n_gpu_layers": 99}
    rows = table(
        project,
        TRADE_OFF,
        speed(18.0, engine="vulkan", run=first),
        speed(51.0, engine="vulkan", run=second),
        speed(50.0, engine="vulkan"),
        fidelity(0.18, engine="vulkan", run=first),
        fidelity(0.19, engine="vulkan", run=second),
    )

    assert [(row["generation t/s"], row["mean KLD"]) for row in rows] == [
        ("51", "0.19"),
        ("50", "–"),
        ("18", "0.18"),
    ]


def test_trade_off_prefers_the_closest_fidelity(project: ProjectPaths) -> None:
    """Same placement first, then same devices, then a record that kept no placement."""
    rows = table(
        project,
        TRADE_OFF,
        speed(50.0),
        speed(30.0, run={"n_gpu_layers": 20}),
        speed(10.0, run={"n_gpu_layers": 0}),
        fidelity(0.1, run={"n_gpu_layers": 20}),
        fidelity(0.2, run={"n_gpu_layers": 99}),
        fidelity(0.3),
    )

    assert [row["mean KLD"] for row in rows] == ["0.2", "0.1", "0.2"]


def test_unknown_builds_are_never_paired(project: ProjectPaths) -> None:
    records = [speed(50.0, engine_version="unknown"), fidelity(0.2, engine_version="unknown")]

    assert table(project, TRADE_OFF, *records) == []


def test_reference_has_no_divergence(project: ProjectPaths) -> None:
    """A reference is identical to itself, even without a record of its own."""
    rows = table(project, TRADE_OFF, speed(50.0), speed(30.0, Q8), fidelity(0.186))

    assert [(row["model"], row["mean KLD"], row["Pareto"]) for row in rows] == [
        (Q4, "0.186", "★"),
        (Q8, "0", "★"),
    ]


def test_speed_shows_the_vram_of_the_run_processes(project: ProjectPaths) -> None:
    """#12: system-wide and per-process VRAM side by side."""
    store = ResultStore(project.results_dir, Redactor(SensitiveTerms([])))
    store.append(
        record(
            "speed",
            "gemma4-e2b:Q4_K_M",
            {"tg_tokens_per_s": 45, "vram_peak_mb": 2071, "vram_process_peak_mb": 1890},
        )
    )
    speed = MarkdownReport(store).render().split("## Speed", 1)[1]

    assert "process VRAM MB" in speed
    assert "| 2071 | 1890 |" in speed


def test_empty_store_gives_a_helpful_report(project: ProjectPaths) -> None:
    store = ResultStore(project.results_dir, Redactor(SensitiveTerms([])))

    assert "No results yet" in MarkdownReport(store).render()


def test_local_programs_have_their_own_section(project: ProjectPaths) -> None:
    store = ResultStore(project.results_dir, Redactor(SensitiveTerms([])))
    store.append(
        record(
            "program",
            "word-stats",
            {
                "n_inputs": 1000,
                "first_response_s": 0.42,
                "latency_p50_ms": 0.8,
                "latency_p95_ms": 1.5,
                "throughput_per_s": 1200.0,
                "peak_rss_mb": 35,
            },
            engine="python",
            placement={"inputs": "conversations.jsonl"},
        )
    )

    text = MarkdownReport(store).render()

    assert "No results yet" not in text
    section = text.split("## Local programs", 1)[1]
    assert "| machine-a1b2c3 | word-stats | python | conversations.jsonl | 1000 |" in section
