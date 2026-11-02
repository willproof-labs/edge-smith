"""macOS adapter: sysctl hardware facts, POSIX permissions, application firewall (inbound)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from edge_smith.hardware.facts import GpuInfo, HardwareFacts
from edge_smith.platforms.base import FirewallSupport, Platform

_SOCKETFILTERFW = "/usr/libexec/ApplicationFirewall/socketfilterfw"


class MacPlatform(Platform):
    """macOS on Apple silicon or Intel."""

    name = "macos"
    firewall_support = FirewallSupport.INBOUND

    def _sysctl(self, key: str) -> str:
        result = self._runner.run(["sysctl", "-n", key])
        return result.stdout.strip() if result.ok else ""

    def probe_hardware(self) -> HardwareFacts:
        """Read CPU, memory and model identifiers with sysctl."""
        brand = self._sysctl("machdep.cpu.brand_string")
        memory = self._sysctl("hw.memsize")
        cores = self._sysctl("hw.physicalcpu")
        threads = self._sysctl("hw.logicalcpu")
        # Apple silicon GPUs are part of the chip and share its unified memory.
        gpus = [GpuInfo(f"{brand} (integrated)")] if brand.startswith("Apple") else []
        return HardwareFacts(
            os=f"macOS {self._product_version()}".strip(),
            cpu_name=brand,
            cpu_cores=int(cores) if cores.isdigit() else None,
            cpu_threads=int(threads) if threads.isdigit() else None,
            ram_total_gb=round(int(memory) / 1024**3, 1) if memory.isdigit() else None,
            gpus=gpus,
            machine_model=self._sysctl("hw.model") or None,
            on_ac_power=self._on_ac_power(),
        )

    def _product_version(self) -> str:
        result = self._runner.run(["sw_vers", "-productVersion"])
        return result.stdout.strip() if result.ok else ""

    def _on_ac_power(self) -> bool | None:
        result = self._runner.run(["pmset", "-g", "batt"])
        return "AC Power" in result.stdout if result.ok else None

    def block_network(self, executables: Sequence[Path]) -> None:
        """Block incoming connections to each binary (needs sudo)."""
        for executable in executables:
            self._runner.run([_SOCKETFILTERFW, "--add", str(executable)]).check()
            self._runner.run([_SOCKETFILTERFW, "--blockapp", str(executable)]).check()
