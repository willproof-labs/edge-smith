"""Measuring a local program on a batch of inputs: speed and peak memory.

The first answer includes start-up (loading a model, a dictionary...) and is reported on
its own; the following answers give the steady-state latency (p50, p95) and throughput.
Memory is the peak resident memory of the program's own process tree, sampled by a
background thread, so other applications do not distort it.
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from edge_smith.errors import ConfigError, EdgeSmithError, ProgramError
from edge_smith.programs.lock import UNFINGERPRINTED
from edge_smith.programs.session import ProgramProcess
from edge_smith.programs.spec import ProgramSpec
from edge_smith.results.record import RunRecord, public_day
from edge_smith.results.store import ResultStore

_MIB = 1024 * 1024


def read_inputs(path: Path, limit: int | None = None) -> list[str]:
    """Read a JSON Lines file of inputs, re-encoded one compact value per line.

    Raises:
        ConfigError: When the file is missing or a line is not JSON.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise ConfigError(f"inputs file not found: {path.name}") from None
    inputs = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            inputs.append(json.dumps(json.loads(line), ensure_ascii=False))
        except json.JSONDecodeError as error:
            raise ConfigError(f"{path.name}, line {number}: not JSON ({error.msg})") from None
        if limit is not None and len(inputs) >= limit:
            break
    return inputs


def _percentile(sorted_values: Sequence[float], share: float) -> float:
    """Nearest-rank percentile of already sorted values."""
    rank = max(1, math.ceil(share * len(sorted_values)))
    return sorted_values[rank - 1]


def summarize(
    first_s: float, latencies_s: Sequence[float], total_s: float, peak_rss_mb: int | None
) -> dict[str, float | None]:
    """Turn raw timings into published metrics.

    Args:
        first_s: Seconds from launch to the first answer.
        latencies_s: Seconds of each following answer.
        total_s: Seconds of the whole run.
        peak_rss_mb: Peak resident memory of the program, in MiB.
    """
    steady = sorted(latencies_s)
    total_steady = sum(steady)
    return {
        "n_inputs": 1 + len(steady),
        "first_response_s": round(first_s, 4),
        "latency_p50_ms": round(_percentile(steady, 0.5) * 1000, 3) if steady else None,
        "latency_p95_ms": round(_percentile(steady, 0.95) * 1000, 3) if steady else None,
        "throughput_per_s": round(len(steady) / total_steady, 2) if total_steady else None,
        "total_s": round(total_s, 4),
        "peak_rss_mb": peak_rss_mb,
    }


def _failed(n_inputs: int, peak_rss_mb: int | None) -> dict[str, float | None]:
    metrics = dict.fromkeys(
        ("first_response_s", "latency_p50_ms", "latency_p95_ms", "throughput_per_s", "total_s")
    )
    return {"n_inputs": n_inputs, **metrics, "peak_rss_mb": peak_rss_mb}


class RssProbe(Protocol):
    """Measures the peak resident memory of a process tree."""

    def start(self, pid: int) -> None:
        """Start sampling the process ``pid`` and its children."""
        ...

    def stop(self) -> int | None:
        """Stop sampling and return the peak in MiB (None when not measurable)."""
        ...


class PsutilRssProbe:
    """Sample the resident memory of a process tree with psutil.

    Args:
        interval: Seconds between samples.
    """

    def __init__(self, interval: float = 0.05) -> None:
        """Prepare the probe."""
        self._interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._peak: int | None = None

    @staticmethod
    def _sample(process: Any) -> int | None:
        import psutil

        try:
            tree = [process, *process.children(recursive=True)]
            return sum(int(member.memory_info().rss) for member in tree)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return None

    def _loop(self, process: Any) -> None:
        while True:
            value = self._sample(process)
            if value is not None:
                self._peak = max(self._peak or 0, value)
            if self._stop.wait(self._interval):
                return

    def start(self, pid: int) -> None:
        """Start the sampling thread (does nothing when psutil is missing)."""
        try:
            import psutil

            process = psutil.Process(pid)
        except (ImportError, Exception):  # no psutil, or the process is already gone
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, args=(process,), daemon=True)
        self._thread.start()

    def stop(self) -> int | None:
        """Stop the thread and return the peak in MiB."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        return None if self._peak is None else max(1, round(self._peak / _MIB))


@dataclass(frozen=True)
class ProgramRun:
    """The published record of a run and the program's answers, in input order."""

    record: RunRecord
    outputs: list[Any]


def _decode(answer: str, number: int) -> Any:
    try:
        return json.loads(answer)
    except json.JSONDecodeError:
        raise ProgramError(f"answer {number} is not JSON: {answer[:80]!r}") from None


class ProgramBenchmark:
    """Run a program on a batch of inputs and publish its speed and memory.

    Args:
        store: Where records are published.
        machine: The machine alias.
        clock: Returns today's date.
        probe: Builds the peak-memory probe of each run.
        timer: Monotonic clock in seconds.
    """

    def __init__(
        self,
        store: ResultStore,
        machine: str,
        clock: Callable[[], date] = date.today,
        probe: Callable[[], RssProbe] = PsutilRssProbe,
        timer: Callable[[], float] = time.perf_counter,
    ) -> None:
        """Store the collaborators."""
        self._store = store
        self._machine = machine
        self._clock = clock
        self._probe = probe
        self._timer = timer

    def run(
        self,
        spec: ProgramSpec,
        argv: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        *,
        inputs: Sequence[str],
        inputs_label: Mapping[str, Any],
        fingerprint: str,
    ) -> ProgramRun:
        """Measure one run and publish it, even when it fails.

        A failure (crash, timeout, broken protocol) is a result too: it is recorded with
        empty timings and the error message in ``notes``.
        """
        outputs: list[Any] = []
        probe = self._probe()
        peak: int | None = None
        start = self._timer()
        try:
            with ProgramProcess(argv, cwd, env, label=spec.name) as program:
                probe.start(program.pid)
                try:
                    first, latencies = self._ask_all(spec, program, inputs, outputs, start)
                finally:
                    peak = probe.stop()
            metrics = summarize(first, latencies, self._timer() - start, peak)
            notes = ""
        except EdgeSmithError as error:
            metrics, notes = _failed(len(inputs), peak), f"failed: {error}"
        record = RunRecord(
            kind="program",
            machine=self._machine,
            day=public_day(self._clock()),
            model=spec.name,
            engine=spec.kind.value,
            engine_version=fingerprint,
            engine_version_source="unknown" if fingerprint == UNFINGERPRINTED else "fingerprint",
            placement={**inputs_label, "n_inputs": len(inputs)},
            metrics=metrics,
            notes=notes,
        )
        self._store.append(record)
        return ProgramRun(record, outputs)

    def _ask_all(
        self,
        spec: ProgramSpec,
        program: ProgramProcess,
        inputs: Sequence[str],
        outputs: list[Any],
        start: float,
    ) -> tuple[float, list[float]]:
        if not inputs:
            raise ProgramError("no input to send")
        first = 0.0
        latencies = []
        for number, line in enumerate(inputs, start=1):
            before = self._timer()
            timeout = spec.startup_timeout_s if number == 1 else spec.timeout_s
            answer = program.ask(line, timeout)
            now = self._timer()
            if number == 1:
                first = now - start
            else:
                latencies.append(now - before)
            outputs.append(_decode(answer, number))
        return first, latencies
