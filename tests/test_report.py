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


def test_empty_store_gives_a_helpful_report(project: ProjectPaths) -> None:
    store = ResultStore(project.results_dir, Redactor(SensitiveTerms([])))

    assert "No results yet" in MarkdownReport(store).render()
