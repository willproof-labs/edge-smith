"""NVIDIA GPU queries through ``nvidia-smi`` (installed with the NVIDIA driver)."""

from __future__ import annotations

from edge_smith.hardware.facts import GpuInfo
from edge_smith.process import CommandRunner


class NvidiaSmi:
    """Query NVIDIA GPUs; absent tooling simply means no NVIDIA GPU.

    Args:
        runner: Runs ``nvidia-smi``.
    """

    def __init__(self, runner: CommandRunner) -> None:
        """Store the runner."""
        self._runner = runner

    def _query(self, fields: str) -> list[list[str]]:
        result = self._runner.run(
            ["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"], timeout=30
        )
        if not result.ok:
            return []
        return [
            [value.strip() for value in line.split(",")]
            for line in result.stdout.splitlines()
            if line.strip()
        ]

    def query(self) -> list[GpuInfo]:
        """Return the name, total VRAM (MiB) and driver version of each NVIDIA GPU."""
        return [
            GpuInfo(name, vram_mb=int(vram) if vram.isdigit() else None, driver=driver or None)
            for name, vram, driver in (
                row[:3] for row in self._query("name,memory.total,driver_version") if len(row) >= 3
            )
        ]

    def memory_used_mb(self) -> list[int]:
        """Return the VRAM currently used on each NVIDIA GPU, in MiB."""
        return [int(row[0]) for row in self._query("memory.used") if row and row[0].isdigit()]

    def process_memory_mb(self) -> dict[int, int | None] | None:
        """Return the VRAM used by each process on NVIDIA GPUs, in MiB, by process id.

        Why: the system-wide figure counts every program on the GPU (#12).

        Returns:
            ``None`` when nvidia-smi is missing or fails. A process whose memory the driver
            hides (``[N/A]``, as under Windows WDDM) maps to ``None``. Process names are
            never read: they can contain user paths.
        """
        result = self._runner.run(
            [
                "nvidia-smi",
                "--query-compute-apps=pid,used_memory",
                "--format=csv,noheader,nounits",
            ],
            timeout=30,
        )
        if not result.ok:
            return None
        usage: dict[int, int | None] = {}
        for line in result.stdout.splitlines():
            pid, _, used = (value.strip() for value in line.partition(","))
            if pid.isdigit():
                usage[int(pid)] = _add(
                    usage.get(int(pid), 0), int(used) if used.isdigit() else None
                )
        return usage


def _add(total: int | None, value: int | None) -> int | None:
    """Sum a process's memory over GPUs; one hidden value hides the total."""
    return None if total is None or value is None else total + value
