"""Peak memory measurement while a benchmark runs.

llama-bench reports speed but not memory. A background thread samples the VRAM used on
NVIDIA GPUs (nvidia-smi) and the RAM used by the system (psutil), and reports the peak
increase over the level measured just before the run. System-wide sampling is imprecise if
other programs allocate memory meanwhile: close them for meaningful numbers.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from edge_smith.hardware.nvidia import NvidiaSmi


@dataclass(frozen=True)
class MemoryPeak:
    """Peak extra memory used during a run, in MiB (None when not measurable)."""

    vram_mb: int | None
    ram_mb: int | None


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


class PollingMemoryProbe:
    """Sample memory periodically in a background thread.

    Args:
        nvidia: Reads VRAM usage of NVIDIA GPUs.
        interval: Seconds between samples.
        ram_reader: Returns system RAM in use (MiB); injectable for tests.
    """

    def __init__(
        self,
        nvidia: NvidiaSmi,
        interval: float = 0.5,
        ram_reader: Callable[[], int | None] = _system_ram_used_mb,
    ) -> None:
        """Prepare the probe."""
        self._nvidia = nvidia
        self._interval = interval
        self._ram_reader = ram_reader
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._baseline: tuple[int | None, int | None] = (None, None)
        self._peak: tuple[int | None, int | None] = (None, None)

    def _sample(self) -> tuple[int | None, int | None]:
        vram = self._nvidia.memory_used_mb()
        return (sum(vram) if vram else None, self._ram_reader())

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            vram, ram = self._sample()
            peak_vram, peak_ram = self._peak
            self._peak = (_max(peak_vram, vram), _max(peak_ram, ram))

    def start(self) -> None:
        """Record the baseline and start the sampling thread."""
        self._baseline = self._peak = self._sample()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> MemoryPeak:
        """Stop the thread and return the peak increase over the baseline."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        return MemoryPeak(
            vram_mb=_difference(self._peak[0], self._baseline[0]),
            ram_mb=_difference(self._peak[1], self._baseline[1]),
        )


class NoMemoryProbe:
    """A probe that measures nothing (for systems without supported tools)."""

    def start(self) -> None:
        """Do nothing."""

    def stop(self) -> MemoryPeak:
        """Return unknown values."""
        return MemoryPeak(None, None)


def _max(current: int | None, value: int | None) -> int | None:
    if current is None:
        return value
    return current if value is None else max(current, value)


def _difference(peak: int | None, baseline: int | None) -> int | None:
    if peak is None or baseline is None:
        return None
    return max(0, peak - baseline)
