"""Markdown report of every published result (``results/REPORT.md``).

The report is regenerated from the JSON Lines files, so it never holds data the result
files do not. Speed is per machine; fidelity does not depend on the device that measured
it, so a model's KL-divergence measured once on the lab machine is joined with the speed
of that model on every machine to show the speed / fidelity trade-off.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from edge_smith.benchmarks.pareto import pareto_front
from edge_smith.results.record import RunRecord
from edge_smith.results.store import ResultStore


def _format(value: Any) -> str:
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value:.1f}" if abs(value) >= 100 else f"{value:.4g}"
    return str(value)


def _table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_format(cell) for cell in row) + " |" for row in rows]
    return lines


def _latest(records: Iterable[RunRecord], key: Any) -> list[RunRecord]:
    """Keep the most recent record for each key (records are in append order)."""
    latest: dict[Any, RunRecord] = {}
    for record in records:
        latest[key(record)] = record
    return list(latest.values())


def _label(record: RunRecord) -> str:
    return str(record.placement.get("label", "default"))


class MarkdownReport:
    """Render the results of a :class:`ResultStore` as Markdown.

    Args:
        store: The published results.
        hardware_dir: Directory of public hardware summaries (``results/hardware``).
    """

    def __init__(self, store: ResultStore, hardware_dir: Path | None = None) -> None:
        """Store the sources."""
        self._store = store
        self._hardware_dir = hardware_dir

    def render(self) -> str:
        """Return the complete report."""
        speed = _latest(
            self._store.records("speed"),
            lambda r: (r.machine, r.model, r.engine, _label(r)),
        )
        fidelity = _latest(
            self._store.records("fidelity"),
            lambda r: (r.model, r.placement.get("reference")),
        )
        programs = _latest(
            self._store.records("program"),
            lambda r: (r.machine, r.model, r.placement.get("inputs")),
        )
        lines = ["# edge-smith results", ""]
        if not speed and not fidelity and not programs:
            lines.append(
                "No results yet. Run `edge-smith quickstart` or `edge-smith bench speed`."
            )
            return "\n".join(lines) + "\n"
        lines += self._machines()
        lines += self._speed(speed)
        lines += self._fidelity(fidelity)
        lines += self._trade_off(speed, fidelity)
        lines += self._programs(programs)
        return "\n".join(lines) + "\n"

    def _machines(self) -> list[str]:
        if self._hardware_dir is None or not self._hardware_dir.is_dir():
            return []
        rows = []
        for path in sorted(self._hardware_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            gpus = ", ".join(gpu["name"] for gpu in data.get("gpus", []))
            rows.append(
                [
                    data.get("alias"),
                    data.get("os"),
                    data.get("cpu", {}).get("name"),
                    data.get("ram", {}).get("total_gb"),
                    gpus or None,
                ]
            )
        if not rows:
            return []
        return ["## Machines", "", *_table(["machine", "OS", "CPU", "RAM GB", "GPUs"], rows), ""]

    @staticmethod
    def _speed(records: list[RunRecord]) -> list[str]:
        if not records:
            return []
        records.sort(key=lambda r: (r.machine, r.model, -(r.metrics.get("tg_tokens_per_s") or 0)))
        rows = [
            [
                r.machine,
                r.model,
                r.engine,
                _label(r),
                r.metrics.get("pp_tokens_per_s"),
                r.metrics.get("tg_tokens_per_s"),
                r.metrics.get("vram_peak_mb"),
                r.metrics.get("vram_process_peak_mb"),
                r.day,
                "failed" if "failed:" in r.notes else "",
            ]
            for r in records
        ]
        headers = [
            "machine",
            "model",
            "engine",
            "placement",
            "prompt t/s",
            "generation t/s",
            "VRAM peak MB",
            "process VRAM MB",
            "day",
            "status",
        ]
        return ["## Speed", "", *_table(headers, rows), ""]

    @staticmethod
    def _fidelity(records: list[RunRecord]) -> list[str]:
        if not records:
            return []
        records.sort(key=lambda r: (str(r.placement.get("reference")), r.metrics.get("kld") or 0))
        rows = [
            [
                r.model,
                r.placement.get("reference"),
                r.metrics.get("ppl"),
                r.metrics.get("kld"),
                r.metrics.get("same_top_p"),
                r.placement.get("chunks"),
            ]
            for r in records
        ]
        headers = ["model", "reference", "PPL", "mean KLD", "same top token %", "chunks"]
        return [
            "## Fidelity",
            "",
            "Lower KL-divergence means closer to the reference. Measured on WikiText-2.",
            "",
            *_table(headers, rows),
            "",
        ]

    @staticmethod
    def _programs(records: list[RunRecord]) -> list[str]:
        if not records:
            return []
        records.sort(key=lambda r: (r.machine, r.model))
        rows = [
            [
                r.machine,
                r.model,
                r.engine,
                r.placement.get("inputs"),
                r.metrics.get("n_inputs"),
                r.metrics.get("first_response_s"),
                r.metrics.get("latency_p50_ms"),
                r.metrics.get("latency_p95_ms"),
                r.metrics.get("throughput_per_s"),
                r.metrics.get("peak_rss_mb"),
                r.day,
                "failed" if "failed:" in r.notes else "",
            ]
            for r in records
        ]
        headers = [
            "machine",
            "program",
            "kind",
            "inputs",
            "n",
            "first answer s",
            "p50 ms",
            "p95 ms",
            "inputs/s",
            "peak memory MB",
            "day",
            "status",
        ]
        return [
            "## Local programs",
            "",
            "The first answer includes start-up; p50, p95 and throughput cover the others.",
            "",
            *_table(headers, rows),
            "",
        ]

    @staticmethod
    def _trade_off(speed: list[RunRecord], fidelity: list[RunRecord]) -> list[str]:
        kld: dict[str, float] = {}
        for record in fidelity:
            reference = str(record.placement.get("reference"))
            kld.setdefault(reference, 0.0)  # a reference is identical to itself
            if record.metrics.get("kld") is not None:
                kld[record.model] = float(record.metrics["kld"] or 0.0)
        best: dict[tuple[str, str], dict[str, Any]] = {}
        for record in speed:
            tg = record.metrics.get("tg_tokens_per_s")
            key = (record.machine, record.model)
            if tg is None or record.model not in kld:
                continue
            if key not in best or tg > best[key]["tg"]:
                best[key] = {
                    "machine": record.machine,
                    "model": record.model,
                    "tg": tg,
                    "kld": kld[record.model],
                    "placement": _label(record),
                }
        if not best:
            return []
        lines = [
            "## Speed / fidelity trade-off",
            "",
            "Best generation speed of each model on each machine, with its KL-divergence. "
            "Rows marked ★ are on the Pareto front: nothing else is both faster and closer.",
            "",
        ]
        rows = []
        for machine in sorted({point["machine"] for point in best.values()}):
            points = [point for point in best.values() if point["machine"] == machine]
            front = {id(p) for p in pareto_front(points, maximize=("tg",), minimize=("kld",))}
            for point in sorted(points, key=lambda p: -p["tg"]):
                rows.append(
                    [
                        machine,
                        point["model"],
                        point["tg"],
                        point["kld"],
                        point["placement"],
                        "★" if id(point) in front else "",
                    ]
                )
        headers = ["machine", "model", "generation t/s", "mean KLD", "placement", "Pareto"]
        return [*lines, *_table(headers, rows), ""]
