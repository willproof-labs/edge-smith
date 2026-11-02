"""Linux adapter: /proc and /sys hardware facts, POSIX permissions.

Linux has no per-program firewall: protection relies on servers binding to 127.0.0.1,
which the security audit checks.
"""

from __future__ import annotations

import platform as stdlib_platform
import re
from collections.abc import Mapping
from pathlib import Path

from edge_smith.hardware.facts import GpuInfo, HardwareFacts
from edge_smith.platforms.base import FirewallSupport, Platform, SocketSource
from edge_smith.process import CommandRunner

_GPU_CLASSES = re.compile(r"(VGA compatible controller|3D controller|Display controller): (.+)$")


class LinuxPlatform(Platform):
    """Linux distributions (and WSL).

    Args:
        runner: Runs external programs.
        environ: Environment variables.
        socket_source: Lists listening sockets.
        fs_root: Root of the file system to read ``/proc`` and ``/sys`` from (tests).
    """

    name = "linux"
    firewall_support = FirewallSupport.NONE

    def __init__(
        self,
        runner: CommandRunner,
        environ: Mapping[str, str] | None = None,
        socket_source: SocketSource | None = None,
        fs_root: Path = Path("/"),
    ) -> None:
        """Store the collaborators and the file-system root."""
        super().__init__(runner, environ, socket_source)
        self._root = fs_root

    def _read(self, relative: str) -> str:
        path = self._root / relative
        try:
            return path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""

    def probe_hardware(self) -> HardwareFacts:
        """Read CPU, memory, machine model and power state from the kernel."""
        cpuinfo = self._read("proc/cpuinfo")
        names = re.findall(r"^model name\s*:\s*(.+)$", cpuinfo, re.MULTILINE)
        cores = re.search(r"^cpu cores\s*:\s*(\d+)$", cpuinfo, re.MULTILINE)
        memory = re.search(r"^MemTotal:\s*(\d+) kB", self._read("proc/meminfo"), re.MULTILINE)
        vendor = self._read("sys/class/dmi/id/sys_vendor")
        product = self._read("sys/class/dmi/id/product_name")
        return HardwareFacts(
            os=f"Linux {stdlib_platform.release()}",
            cpu_name=names[0].strip() if names else stdlib_platform.processor(),
            cpu_cores=int(cores.group(1)) if cores else None,
            cpu_threads=len(re.findall(r"^processor\s*:", cpuinfo, re.MULTILINE)) or None,
            ram_total_gb=round(int(memory.group(1)) / 1024**2, 1) if memory else None,
            gpus=self._gpus(),
            machine_model=f"{vendor} {product}".strip() or None,
            serial_number=self._read("sys/class/dmi/id/product_serial") or None,
            on_ac_power=self._on_ac_power(),
        )

    def _gpus(self) -> list[GpuInfo]:
        result = self._runner.run(["lspci"])
        if not result.ok:
            return []
        matches = (_GPU_CLASSES.search(line) for line in result.stdout.splitlines())
        return [GpuInfo(match.group(2).strip()) for match in matches if match]

    def _on_ac_power(self) -> bool | None:
        supplies = self._root / "sys" / "class" / "power_supply"
        if not supplies.is_dir():
            return None
        for supply in sorted(supplies.iterdir()):
            if supply.name.upper().startswith(("AC", "ADP")) and (supply / "online").is_file():
                return (supply / "online").read_text(encoding="utf-8").strip() == "1"
        return None
