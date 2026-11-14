"""Tests for edge_smith.report: the Markdown summary of every published result."""

from __future__ import annotations

from edge_smith.paths import ProjectPaths
from edge_smith.report.markdown import MarkdownReport
from edge_smith.results.privacy import Redactor, SensitiveTerms
from edge_smith.results.record import RunRecord
from edge_smith.results.store import ResultStore


def record(kind: str, model: str, metrics: dict[str, float | None], **extra: object) -> RunRecord:
    return RunRecord(
        kind=kind,
        machine=str(extra.get("machine", "machine-a1b2c3")),
        day="2026-11-02",
        model=model,
        engine=str(extra.get("engine", "cuda")),
        engine_version="b6990",
        placement=dict(extra.get("placement", {"label": "default"})),  # type: ignore[call-overload]
        metrics=metrics,
    )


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


def test_trade_off_joins_each_machine_speed_with_device_independent_fidelity(
    project: ProjectPaths,
) -> None:
    text = MarkdownReport(fill(project)).render()
    trade_off = text.split("## Speed / fidelity trade-off", 1)[1]

    # Fidelity was measured once, on the lab machine; it applies to the phone as well.
    assert "| machine-phone1 | gemma4-e2b:Q4_K_M |" in trade_off
    # The reference itself has a KL-divergence of zero by definition.
    assert "| machine-a1b2c3 | gemma4-e2b:Q8_0 |" in trade_off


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
