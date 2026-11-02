"""Tests for edge_smith.hardware: full private inventory and public summary."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from edge_smith.config import HardwarePublication, PrivacyPolicy
from edge_smith.hardware.facts import GpuInfo, HardwareFacts, MemoryModule
from edge_smith.hardware.inventory import HardwareInventory, load_private_terms, os_family
from edge_smith.hardware.nvidia import NvidiaSmi
from tests.fakes import FakeRunner, failed, ok

FACTS = HardwareFacts(
    os="Microsoft Windows 11 Home 10.0.26200",
    cpu_name="Intel(R) Core(TM) Ultra 7 155H",
    cpu_cores=16,
    cpu_threads=22,
    ram_total_gb=16.0,
    ram_speed_mts=3200,
    gpus=[GpuInfo("Intel(R) Arc(TM) Graphics"), GpuInfo("NVIDIA GeForce RTX 4060 Laptop GPU")],
    machine_model="ACME Laptop 15-zz1000",
    serial_number="5CD1234XYZ",
    memory_modules=[MemoryModule("DIMM 1", 8, "RAM-PART-0001")],
    on_ac_power=True,
)


class FakePlatform:
    name = "windows"

    def probe_hardware(self) -> HardwareFacts:
        return FACTS


def make_inventory(nvidia_output: str | None) -> HardwareInventory:
    response = ok(nvidia_output) if nvidia_output is not None else failed(code=127)
    return HardwareInventory(
        platform=FakePlatform(),
        nvidia=NvidiaSmi(FakeRunner({"nvidia-smi": response})),
        hostname="ALICE-LAPTOP",
    )


def test_nvidia_smi_output_is_parsed() -> None:
    gpus = NvidiaSmi(
        FakeRunner({"nvidia-smi": ok("NVIDIA GeForce RTX 4060 Laptop GPU, 4096, 560.94\n")})
    )

    assert gpus.query() == [
        GpuInfo("NVIDIA GeForce RTX 4060 Laptop GPU", vram_mb=4096, driver="560.94")
    ]


def test_missing_nvidia_smi_means_no_nvidia_gpu() -> None:
    assert NvidiaSmi(FakeRunner()).query() == []


def test_vram_from_nvidia_smi_enriches_the_gpu_list() -> None:
    report = make_inventory("NVIDIA GeForce RTX 4060 Laptop GPU, 4096, 560.94\n").collect()

    rtx = next(gpu for gpu in report.facts.gpus if "RTX" in gpu.name)
    assert rtx.vram_mb == 4096
    assert rtx.driver == "560.94"


def test_private_inventory_keeps_everything(tmp_path: Path) -> None:
    report = make_inventory(None).collect()
    path = tmp_path / "private" / "hardware-full.json"

    report.save_private(path)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["hostname"] == "ALICE-LAPTOP"
    assert saved["facts"]["serial_number"] == "5CD1234XYZ"


def test_public_summary_at_class_level_has_no_identifying_detail() -> None:
    report = make_inventory("NVIDIA GeForce RTX 4060 Laptop GPU, 4096, 560.94\n").collect()

    summary = report.public_summary(PrivacyPolicy(), alias="machine-a1b2c3", day=date(2026, 11, 2))

    assert summary["alias"] == "machine-a1b2c3"
    assert summary["day"] == "2026-11-02"
    assert summary["os"] == "Windows 11"
    assert summary["cpu"] == {"name": FACTS.cpu_name, "cores": 16, "threads": 22}
    assert summary["gpus"] == [
        {"name": "Intel(R) Arc(TM) Graphics", "vram_mb": None},
        {"name": "NVIDIA GeForce RTX 4060 Laptop GPU", "vram_mb": 4096},
    ]
    text = json.dumps(summary)
    for secret in ("ALICE-LAPTOP", "ACME Laptop", "5CD1234XYZ", "RAM-PART", "560.94"):
        assert secret not in text


def test_public_summary_at_none_level_has_only_the_alias() -> None:
    report = make_inventory(None).collect()

    summary = report.public_summary(
        PrivacyPolicy(publish_hardware=HardwarePublication.NONE),
        alias="machine-a1b2c3",
        day=date(2026, 11, 2),
    )

    assert set(summary) == {"alias", "day", "os"}


def test_identifying_values_become_sensitive_terms() -> None:
    terms = {term.value: term.label for term in make_inventory(None).collect().sensitive_terms()}

    assert terms == {
        "ACME Laptop 15-zz1000": "<machine-model>",
        "5CD1234XYZ": "<serial>",
        "RAM-PART-0001": "<ram-part>",
    }


def test_os_family_drops_editions_and_build_numbers() -> None:
    assert os_family("Microsoft Windows 11 Home 10.0.26200") == "Windows 11"
    assert os_family("Microsoft Windows 10 Famille 10.0.19045") == "Windows 10"
    assert os_family("macOS 15.1 (24B83)") == "macOS 15"
    assert os_family("Linux 6.8.0-45-generic") == "Linux"


def test_private_terms_can_be_reloaded_from_a_saved_inventory(tmp_path: Path) -> None:
    path = tmp_path / "hardware-full.json"
    make_inventory(None).collect().save_private(path)

    labels = {term.label for term in load_private_terms(path)}

    assert labels == {"<machine-model>", "<serial>", "<ram-part>"}
    assert load_private_terms(tmp_path / "missing.json") == []
