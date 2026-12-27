"""Markdown report of every published result (``results/REPORT.md``).

Why: the result files keep every measurement; a reader compares configurations, and needs
the latest measurement of each one.
Role: merges the records of one same configuration only (#80), then shows speed, fidelity,
their trade-off and local programs. The report is regenerated from the JSON Lines files, so
it never holds data they do not.
Not here: the result files themselves (``results/store.py``) and the rule of the Pareto front
(``benchmarks/pareto.py``).
"""

from __future__ import annotations

import json
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from edge_smith.benchmarks.pareto import pareto_front
from edge_smith.engines.llama_cpp import UNKNOWN, Placement
from edge_smith.results.record import RunRecord
from edge_smith.results.store import ResultStore


def _format(value: Any) -> str:
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value:.1f}" if abs(value) >= 100 else f"{value:.4g}"
    return str(value).replace("|", r"\|")  # a tensor rule may hold the column separator


def _table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_format(cell) for cell in row) + " |" for row in rows]
    return lines


# ---------------------------------------------------------------------------
# Which records describe the same configuration
# ---------------------------------------------------------------------------
def _latest(records: Iterable[RunRecord], key: Any) -> list[RunRecord]:
    """Keep the most recent record for each key, in the order they were measured."""
    latest: dict[Any, RunRecord] = {}
    for record in records:
        latest.pop(key(record), None)
        latest[key(record)] = record
    return list(latest.values())


def _frozen(value: Any) -> Hashable:
    """Return a hashable copy of JSON data, in which 3 and 3.0 are equal."""
    if isinstance(value, Mapping):
        return frozenset((key, _frozen(item)) for key, item in value.items())
    if isinstance(value, list | tuple):
        return tuple(_frozen(item) for item in value)
    return value  # type: ignore[no-any-return]


def _build(record: RunRecord) -> tuple[Hashable, ...]:
    """Return the machine, engine and build; an unknown build equals no other (#58)."""
    version = record.engine_version
    return (record.machine, record.engine, version, id(record) if version == UNKNOWN else None)


def _configuration(record: RunRecord) -> tuple[Hashable, ...]:
    """Return all that makes a measurement distinct from another one."""
    return (record.model, *_build(record), _frozen(record.placement))


# ---------------------------------------------------------------------------
# Where a run was placed
# ---------------------------------------------------------------------------
def _placement(record: RunRecord) -> Placement | None:
    """Return the placement, or None for a fidelity record made before it was kept (#80)."""
    known = Placement.__dataclass_fields__
    options = {key: value for key, value in record.placement.items() if key in known}
    return Placement.from_dict(options) if "n_gpu_layers" in options else None


def _describe_placement(record: RunRecord) -> str | None:
    """Return the devices, then the options under their llama.cpp names (``ngl 99``)."""
    placement = _placement(record)
    if placement is None:
        return None
    # The report is made to be shared: it counts the RPC servers and hides their addresses.
    arguments = replace(placement, devices=None, rpc=()).bench_args()
    parts = ["/".join(placement.devices) if placement.devices else "default devices"]
    parts += [
        f"{flag.lstrip('-')} {value}"
        for flag, value in zip(arguments[::2], arguments[1::2], strict=True)
    ]
    if placement.rpc:
        parts.append(f"{len(placement.rpc)} RPC server(s)")
    label = record.placement.get("label", "default")
    return ("" if label == "default" else f"{label}: ") + ", ".join(parts)


def _tokens(record: RunRecord) -> str:
    """Return the prompt and generated tokens of a speed run, e.g. ``512 + 128``."""
    return f"{record.placement.get('prompt', '?')} + {record.placement.get('generate', '?')}"


# ---------------------------------------------------------------------------
# Which fidelity goes with a speed
# ---------------------------------------------------------------------------
def _holds_for(fidelity: RunRecord, speed: RunRecord) -> bool:
    """Tell whether both runs used the same machine, engine, build and devices.

    A fidelity record that kept no placement is trusted for every device of its engine.
    """
    measured, wanted = _placement(fidelity), _placement(speed)
    same_devices = measured is None or wanted is None or measured.devices == wanted.devices
    return _build(fidelity) == _build(speed) and same_devices


def _divergence(speed: RunRecord, fidelity: Iterable[RunRecord]) -> float | None:
    """Return the KL-divergence to show next to a speed, or None when nothing matches.

    The same placement is preferred, then the same devices, then the latest record.
    """
    matching = [record for record in fidelity if _holds_for(record, speed)]
    own = [r for r in matching if r.model == speed.model and r.metrics.get("kld") is not None]
    if own:
        wanted = _placement(speed)
        by_closeness = sorted(
            own, key=lambda r: (_placement(r) == wanted, _placement(r) is not None)
        )
        return by_closeness[-1].metrics["kld"]
    is_reference = any(r.placement.get("reference") == speed.model for r in matching)
    return 0.0 if is_reference else None  # a reference is identical to itself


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
        speed = _latest(self._store.records("speed"), _configuration)
        fidelity = _latest(self._store.records("fidelity"), _configuration)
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
        rows = [
            [
                r.machine,
                r.model,
                r.engine,
                r.engine_version,
                _describe_placement(r),
                _tokens(r),
                r.metrics.get("pp_tokens_per_s"),
                r.metrics.get("tg_tokens_per_s"),
                r.metrics.get("vram_peak_mb"),
                r.metrics.get("vram_process_peak_mb"),
                r.day,
                "failed" if "failed:" in r.notes else "",
            ]
            for r in sorted(
                records,
                key=lambda r: (r.machine, r.model, -(r.metrics.get("tg_tokens_per_s") or 0)),
            )
        ]
        headers = [
            "machine",
            "model",
            "engine",
            "version",
            "placement",
            "tokens",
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
        rows = [
            [
                r.machine,
                r.model,
                r.placement.get("reference"),
                r.engine,
                r.engine_version,
                _describe_placement(r),
                r.metrics.get("ppl"),
                r.metrics.get("kld"),
                r.metrics.get("same_top_p"),
                r.placement.get("context"),
                r.placement.get("chunks"),
                r.day,
            ]
            for r in sorted(
                records,
                key=lambda r: (str(r.placement.get("reference")), r.metrics.get("kld") or 0),
            )
        ]
        headers = [
            "machine",
            "model",
            "reference",
            "engine",
            "version",
            "placement",
            "PPL",
            "mean KLD",
            "same top token %",
            "context",
            "chunks",
            "day",
        ]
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
        points: list[dict[str, Any]] = [
            {
                "record": record,
                "tg": record.metrics["tg_tokens_per_s"],
                "kld": _divergence(record, fidelity),
            }
            for record in speed
            if record.metrics.get("tg_tokens_per_s") is not None
        ]
        if all(point["kld"] is None for point in points):
            return []
        rows = []
        for machine in sorted({point["record"].machine for point in points}):
            mine = [point for point in points if point["record"].machine == machine]
            front = {id(p) for p in pareto_front(mine, maximize=("tg",), minimize=("kld",))}
            for point in sorted(mine, key=lambda p: -p["tg"]):
                record = point["record"]
                rows.append(
                    [
                        machine,
                        record.model,
                        record.engine,
                        record.engine_version,
                        _describe_placement(record),
                        _tokens(record),
                        point["tg"],
                        point["kld"],
                        "★" if id(point) in front else "",
                    ]
                )
        headers = [
            "machine",
            "model",
            "engine",
            "version",
            "placement",
            "tokens",
            "generation t/s",
            "mean KLD",
            "Pareto",
        ]
        return [
            "## Speed / fidelity trade-off",
            "",
            "Each speed with the KL-divergence measured on the same machine, engine, build and "
            "devices. Rows marked ★ are on the Pareto front of their machine: nothing else is "
            "both faster and closer. A speed without a matching fidelity shows – and stays out "
            "of the front.",
            "",
            *_table(headers, rows),
            "",
        ]
