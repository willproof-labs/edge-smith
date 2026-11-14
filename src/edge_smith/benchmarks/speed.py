"""Speed benchmark: llama-bench throughput plus peak memory, stored as a run record."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

from edge_smith.benchmarks.memory import MemoryProbe
from edge_smith.engines.llama_cpp import BenchRow, LlamaCppEngine, Placement
from edge_smith.errors import EdgeSmithError
from edge_smith.results.record import RunRecord, public_day
from edge_smith.results.store import ResultStore


def _metrics(rows: list[BenchRow]) -> dict[str, float | None]:
    prompt = next((row for row in rows if row.n_prompt and not row.n_gen), None)
    generation = next((row for row in rows if row.n_gen and not row.n_prompt), None)
    return {
        "pp_tokens_per_s": prompt.tokens_per_second if prompt else None,
        "pp_stddev": prompt.stddev if prompt else None,
        "tg_tokens_per_s": generation.tokens_per_second if generation else None,
        "tg_stddev": generation.stddev if generation else None,
    }


class SpeedBenchmark:
    """Measure how fast a model runs with a given placement.

    Args:
        store: Where records are published.
        machine: The machine alias.
        memory: Peak-memory probe.
        clock: Returns today's date.
    """

    def __init__(
        self,
        store: ResultStore,
        machine: str,
        memory: MemoryProbe,
        clock: Callable[[], date] = date.today,
    ) -> None:
        """Store the collaborators."""
        self._store = store
        self._machine = machine
        self._memory = memory
        self._clock = clock

    def run(
        self,
        engine: LlamaCppEngine,
        model_ref: str,
        model_path: Path,
        placement: Placement,
        *,
        prompt: int = 512,
        generate: int = 128,
        reps: int = 5,
        label: str = "default",
        notes: str = "",
    ) -> RunRecord:
        """Run llama-bench once and publish the record, even when the run fails.

        A failure (for instance a model that does not fit in VRAM) is a result too: it is
        recorded with empty metrics and the error message in ``notes``.
        """
        self._memory.start()
        try:
            metrics = _metrics(engine.bench(model_path, placement, prompt, generate, reps))
            outcome = notes
        except EdgeSmithError as error:
            metrics = _metrics([])
            outcome = f"{notes} failed: {error}".strip()
        finally:
            peak = self._memory.stop()
        metrics.update(
            {
                "vram_peak_mb": peak.vram_mb,
                "vram_process_peak_mb": peak.process_vram_mb,
                "ram_peak_mb": peak.ram_mb,
            }
        )
        version = engine.identify()
        record = RunRecord(
            kind="speed",
            machine=self._machine,
            day=public_day(self._clock()),
            model=model_ref,
            engine=engine.name,
            engine_version=version.tag,
            engine_version_source=version.source,
            placement={
                "label": label,
                **placement.to_dict(),
                "prompt": prompt,
                "generate": generate,
            },
            metrics=metrics,
            notes=outcome,
        )
        self._store.append(record)
        return record
