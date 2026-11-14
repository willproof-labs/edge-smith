"""Measure peak memory while a benchmark runs.

Why: llama-bench reports speed, not memory.
Role: samples NVIDIA VRAM and system RAM and reports the peak increase; samples the VRAM of
the run's own processes and reports its peak (#12).
Not here: GPUs other than NVIDIA.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from edge_smith.hardware.nvidia import NvidiaSmi


@dataclass(frozen=True)
class MemoryPeak:
    """Peak memory of a run, in MiB (None when not measurable).

    ``vram_mb`` and ``ram_mb`` are system-wide increases; ``process_vram_mb`` is the
    highest VRAM used by the run's own processes.
    """

    vram_mb: int | None
    ram_mb: int | None
    process_vram_mb: int | None = None


class MemoryProbe(Protocol):
    """Measures peak memory between :meth:`start` and :meth:`stop`."""

    def start(self) -> None:
        """Record the baseline and start sampling."""
        ...

    def stop(self) -> MemoryPeak:
        """Stop sampling and return the peak increase."""
        ...


def _system_ram_used_mb() -> int | None:
    try:
        import psutil
    except ImportError:
        return None
    return int(psutil.virtual_memory().used // (1024 * 1024))


def _child_pids() -> set[int] | None:
    """Ids of every process this one started, at any depth."""
    try:
        import psutil

        return {child.pid for child in psutil.Process(os.getpid()).children(recursive=True)}
    except Exception:  # no psutil, or the process table cannot be read
        return None


class _Unknown:
    """Marks a per-process peak that can no longer be known."""


_UNKNOWN = _Unknown()


class PollingMemoryProbe:
    """Sample memory periodically in a background thread.

    Args:
        nvidia: Reads VRAM usage of NVIDIA GPUs.
        interval: Seconds between samples.
        ram_reader: Returns system RAM in use (MiB); injectable for tests.
        run_pids: Returns the ids of the run's processes; injectable for tests.
    """

    def __init__(
        self,
        nvidia: NvidiaSmi,
        interval: float = 0.5,
        ram_reader: Callable[[], int | None] = _system_ram_used_mb,
        run_pids: Callable[[], set[int] | None] = _child_pids,
    ) -> None:
        """Prepare the probe."""
        self._nvidia = nvidia
        self._interval = interval
        self._ram_reader = ram_reader
        self._run_pids = run_pids
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._baseline: tuple[int | None, int | None] = (None, None)
        self._peak: tuple[int | None, int | None] = (None, None)
        self._process_peak: int | None | _Unknown = None

    def _sample(self) -> tuple[int | None, int | None]:
        vram = self._nvidia.memory_used_mb()
        return (sum(vram) if vram else None, self._ram_reader())

    def _process_vram(self) -> int | None | _Unknown:
        usage = self._nvidia.process_memory_mb()
        pids = self._run_pids()
        if usage is None or pids is None:
            return _UNKNOWN
        values = [usage[pid] for pid in pids if pid in usage]
        if any(value is None for value in values):
            return _UNKNOWN
        return sum(value for value in values if value is not None)

    def _sample_processes(self) -> None:
        value = self._process_vram()
        if isinstance(value, _Unknown) or isinstance(self._process_peak, _Unknown):
            self._process_peak = _UNKNOWN
        else:
            self._process_peak = _max(self._process_peak, value)

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            vram, ram = self._sample()
            peak_vram, peak_ram = self._peak
            self._peak = (_max(peak_vram, vram), _max(peak_ram, ram))
            self._sample_processes()

    def start(self) -> None:
        """Record the baseline and start the sampling thread."""
        self._baseline = self._peak = self._sample()
        self._process_peak = None
        self._sample_processes()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> MemoryPeak:
        """Stop the thread and return the peaks.

        The per-process peak is ``None`` as soon as one sample could not be read: an
        unknown value is never replaced by a guess.
        """
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        process = self._process_peak
        return MemoryPeak(
            vram_mb=_difference(self._peak[0], self._baseline[0]),
            ram_mb=_difference(self._peak[1], self._baseline[1]),
            process_vram_mb=None if isinstance(process, _Unknown) else process,
        )


class NoMemoryProbe:
    """A probe that measures nothing (for systems without supported tools)."""

    def start(self) -> None:
        """Do nothing."""

    def stop(self) -> MemoryPeak:
        """Return unknown values."""
        return MemoryPeak(None, None, None)


def _max(current: int | None, value: int | None) -> int | None:
    if current is None:
        return value
    return current if value is None else max(current, value)


def _difference(peak: int | None, baseline: int | None) -> int | None:
    if peak is None or baseline is None:
        return None
    return max(0, peak - baseline)
