"""Plain data describing the hardware of a machine, as probed by a platform adapter."""

from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class GpuInfo:
    """One graphics adapter."""

    name: str
    vram_mb: int | None = None
    driver: str | None = None  # private: driver versions narrow down the machine

    def with_details(self, vram_mb: int | None, driver: str | None) -> GpuInfo:
        """Return a copy completed with values found by another probe."""
        return replace(self, vram_mb=vram_mb or self.vram_mb, driver=driver or self.driver)


@dataclass(frozen=True)
class MemoryModule:
    """One RAM module (private: part numbers identify the machine's configuration)."""

    slot: str
    size_gb: int
    part: str


@dataclass(frozen=True)
class HardwareFacts:
    """Everything a platform adapter could learn about the machine.

    Fields marked private in comments never leave ``private/``.
    """

    os: str
    cpu_name: str
    cpu_cores: int | None = None
    cpu_threads: int | None = None
    ram_total_gb: float | None = None
    ram_speed_mts: int | None = None
    gpus: list[GpuInfo] = field(default_factory=list)
    machine_model: str | None = None  # private
    serial_number: str | None = None  # private
    memory_modules: list[MemoryModule] = field(default_factory=list)  # private
    on_ac_power: bool | None = None
