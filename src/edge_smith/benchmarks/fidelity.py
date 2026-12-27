"""Fidelity benchmark: how far a quantized model drifts from a higher-precision reference.

Perplexity alone hides a lot: two models can have the same perplexity while predicting
different tokens. llama.cpp's KL-divergence mode compares, token by token, the probability
distribution of the candidate with the one of the reference (typically the Q8_0 file of
the same model), which is the most sensitive cheap measure of quantization damage.

The reference logits are computed once per (reference, engine, build, placement, context,
chunks) and cached in ``datasets/kld/``, so a record never mixes two engines (#58); logits
from a build that cannot be identified are recomputed every time. They are large: roughly
``vocabulary size x 2 bytes`` per scored token, which is why runs are limited to a number
of chunks by default.

Each record keeps the placement of its run next to the reference, dataset, context and chunks:
two devices of one engine do not compute exactly the same numbers (#80).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

from edge_smith.engines.llama_cpp import UNKNOWN, LlamaCppEngine, PerplexityResult, Placement
from edge_smith.results.record import RunRecord, public_day
from edge_smith.results.store import ResultStore

#: 20 chunks of 512 tokens keep a 262k-vocabulary reference file around 2.7 GB.
DEFAULT_CHUNKS = 20
DEFAULT_CONTEXT = 512

ModelFile = tuple[str, Path]  # (reference such as "gemma4-e2b:Q8_0", file path)


def _file_label(reference: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", reference)


class FidelityBenchmark:
    """Measure perplexity and KL-divergence of quantized models.

    Args:
        store: Where records are published.
        machine: The machine alias.
        cache_dir: Directory for reference logits (never versioned).
        clock: Returns today's date.
    """

    def __init__(
        self,
        store: ResultStore,
        machine: str,
        cache_dir: Path,
        clock: Callable[[], date] = date.today,
    ) -> None:
        """Store the collaborators."""
        self._store = store
        self._machine = machine
        self._cache = cache_dir
        self._clock = clock

    def reference_file(
        self,
        reference: str,
        engine: str,
        build: str,
        placement: Placement,
        context: int,
        chunks: int | None,
    ) -> Path:
        """Return where the logits of ``reference`` computed by ``engine`` are cached."""
        where = hashlib.sha256(repr(placement).encode()).hexdigest()[:8]
        label = _file_label(f"{reference}-{engine}-{build}-p{where}")
        return self._cache / f"{label}-ctx{context}-chunks{chunks or 'all'}.kld"

    def compare(
        self,
        engine: LlamaCppEngine,
        candidate: ModelFile,
        reference: ModelFile,
        text_file: Path,
        placement: Placement,
        context: int = DEFAULT_CONTEXT,
        chunks: int | None = DEFAULT_CHUNKS,
    ) -> RunRecord:
        """Compare ``candidate`` with ``reference`` and publish the record."""
        build = engine.identify().tag
        base = self.reference_file(reference[0], engine.name, build, placement, context, chunks)
        if build == UNKNOWN or not base.is_file():
            self._cache.mkdir(parents=True, exist_ok=True)
            result = engine.perplexity(
                reference[1],
                placement,
                text_file=text_file,
                kld_base=base,
                context=context,
                chunks=chunks,
            )
            self._publish(engine, reference[0], reference[0], result, placement, context, chunks)
        result = engine.perplexity(
            candidate[1],
            placement,
            kld_base=base,
            compute_kld=True,
            context=context,
            chunks=chunks,
        )
        return self._publish(
            engine, candidate[0], reference[0], result, placement, context, chunks
        )

    def _publish(
        self,
        engine: LlamaCppEngine,
        model: str,
        reference: str,
        result: PerplexityResult,
        placement: Placement,
        context: int,
        chunks: int | None,
    ) -> RunRecord:
        is_reference = model == reference
        version = engine.identify()
        record = RunRecord(
            kind="fidelity",
            machine=self._machine,
            day=public_day(self._clock()),
            model=model,
            engine=engine.name,
            engine_version=version.tag,
            engine_version_source=version.source,
            placement={
                "reference": reference,
                "dataset": "wikitext-2-raw/wiki.test.raw",
                "context": context,
                "chunks": chunks,
                **placement.to_dict(),
            },
            metrics={
                "ppl": result.ppl,
                "ppl_error": result.ppl_error,
                "ppl_base": result.ppl_base,
                "kld": 0.0 if is_reference else result.kld,
                "kld_error": result.kld_error,
                "kld_max": result.kld_max,
                "same_top_p": 100.0 if is_reference else result.same_top_p,
            },
        )
        self._store.append(record)
        return record
