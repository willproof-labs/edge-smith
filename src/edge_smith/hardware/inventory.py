"""Hardware inventory: a complete private record and a minimal public summary.

The complete inventory (host name, machine model, serial number, RAM part numbers, driver
versions) is written to ``private/hardware-full.json`` and never versioned. Its identifying
values also feed the redactor, so they are removed if a third-party tool echoes them. The
public summary keeps only what helps compare machines, at the level chosen in
``config/privacy.toml``.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from edge_smith.config import HardwarePublication, PrivacyPolicy
from edge_smith.hardware.facts import GpuInfo, HardwareFacts, MemoryModule
from edge_smith.hardware.nvidia import NvidiaSmi
from edge_smith.results.privacy import SensitiveTerm
from edge_smith.results.record import public_day


class HardwareProbe(Protocol):
    """The part of a platform adapter the inventory needs."""

    name: str

    def probe_hardware(self) -> HardwareFacts:
        """Return the hardware facts of the machine."""
        ...


def os_family(description: str) -> str:
    """Reduce an OS description to its family and major version, e.g. ``Windows 11``."""
    windows = re.search(r"Windows (\d+)", description)
    if windows:
        return f"Windows {windows.group(1)}"
    mac = re.search(r"macOS (\d+)", description)
    if mac:
        return f"macOS {mac.group(1)}"
    return description.split()[0] if description.split() else "unknown"


def _merge_gpus(platform_gpus: list[GpuInfo], nvidia_gpus: list[GpuInfo]) -> list[GpuInfo]:
    """Complete the platform's GPU list with VRAM and driver reported by nvidia-smi."""
    merged = list(platform_gpus)
    for nvidia in nvidia_gpus:
        for index, gpu in enumerate(merged):
            if nvidia.name.lower() in gpu.name.lower() or gpu.name.lower() in nvidia.name.lower():
                merged[index] = gpu.with_details(nvidia.vram_mb, nvidia.driver)
                break
        else:
            merged.append(nvidia)
    return merged


@dataclass(frozen=True)
class InventoryReport:
    """The result of one inventory: full facts plus the host name."""

    facts: HardwareFacts
    hostname: str

    def save_private(self, path: Path) -> None:
        """Write the complete inventory to ``path`` (inside ``private/``)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"hostname": self.hostname, "facts": asdict(self.facts)}
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def public_summary(
        self, policy: PrivacyPolicy, alias: str, day: date | None = None
    ) -> dict[str, Any]:
        """Return what may be published about this machine."""
        facts = self.facts
        summary: dict[str, Any] = {
            "alias": alias,
            "day": public_day(day),
            "os": os_family(facts.os),
        }
        if policy.publish_hardware is HardwarePublication.CLASS:
            summary["cpu"] = {
                "name": facts.cpu_name,
                "cores": facts.cpu_cores,
                "threads": facts.cpu_threads,
            }
            summary["ram"] = {"total_gb": facts.ram_total_gb, "speed_mts": facts.ram_speed_mts}
            summary["gpus"] = [{"name": gpu.name, "vram_mb": gpu.vram_mb} for gpu in facts.gpus]
        return summary

    def sensitive_terms(self) -> list[SensitiveTerm]:
        """Return the identifying values of this machine, for the redactor."""
        terms = []
        if self.facts.machine_model:
            terms.append(SensitiveTerm(self.facts.machine_model, "<machine-model>"))
        if self.facts.serial_number:
            terms.append(SensitiveTerm(self.facts.serial_number, "<serial>"))
        parts = {module.part for module in self.facts.memory_modules if module.part}
        terms.extend(SensitiveTerm(part, "<ram-part>") for part in sorted(parts))
        return terms


class HardwareInventory:
    """Collect hardware facts from the platform and from vendor tools.

    Args:
        platform: The operating-system adapter.
        nvidia: The nvidia-smi probe.
        hostname: The machine's network name (stays private).
    """

    def __init__(self, platform: HardwareProbe, nvidia: NvidiaSmi, hostname: str) -> None:
        """Store the probes."""
        self._platform = platform
        self._nvidia = nvidia
        self._hostname = hostname

    def collect(self) -> InventoryReport:
        """Probe the machine and return the complete report."""
        facts = self._platform.probe_hardware()
        gpus = _merge_gpus(facts.gpus, self._nvidia.query())
        return InventoryReport(facts=replace(facts, gpus=gpus), hostname=self._hostname)


def load_private_terms(path: Path) -> list[SensitiveTerm]:
    """Return the identifying values stored in a previous private inventory, if any."""
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    facts = data.get("facts", {})
    report = InventoryReport(
        facts=HardwareFacts(
            os=facts.get("os", ""),
            cpu_name=facts.get("cpu_name", ""),
            machine_model=facts.get("machine_model"),
            serial_number=facts.get("serial_number"),
            memory_modules=[
                MemoryModule(
                    str(m.get("slot", "")), int(m.get("size_gb", 0)), str(m.get("part", ""))
                )
                for m in facts.get("memory_modules", [])
            ],
        ),
        hostname=data.get("hostname", ""),
    )
    return report.sensitive_terms()
