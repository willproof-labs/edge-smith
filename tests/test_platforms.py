"""Tests for edge_smith.platforms: operating-system specific operations."""

from __future__ import annotations

import json
import os
import stat
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from edge_smith.platforms import get_platform
from edge_smith.platforms.base import FirewallSupport
from edge_smith.platforms.linux import LinuxPlatform
from edge_smith.platforms.macos import MacPlatform
from edge_smith.platforms.windows import WindowsPlatform
from edge_smith.process import CommandResult
from tests.conftest import write_file
from tests.fakes import FakeRunner, ok

WINDOWS_PROBE = {
    "cpu": {"name": " Intel(R) Core(TM) Ultra 7 155H ", "cores": 16, "threads": 22},
    "machine": {"vendor": "ACME", "model": "Laptop 15-zz1000", "serial": "5CD1234XYZ"},
    "ram": [
        {"slot": "DIMM 1", "bytes": 8589934592, "part": "RAM-PART-0001 ", "speed": 3200},
        {"slot": "DIMM 2", "bytes": 8589934592, "part": "RAM-PART-0001", "speed": 3200},
    ],
    "gpus": [
        {"name": "Intel(R) Arc(TM) Graphics", "driver": "31.0.101.5590"},
        {"name": "NVIDIA GeForce RTX 4060 Laptop GPU", "driver": "32.0.15.6094"},
    ],
    "on_ac": True,
    "os": "Microsoft Windows 11 Home 10.0.26200",
}


def test_factory_picks_the_platform_of_the_system() -> None:
    runner = FakeRunner()

    assert isinstance(get_platform("Windows", runner), WindowsPlatform)
    assert isinstance(get_platform("Linux", runner), LinuxPlatform)
    assert isinstance(get_platform("Darwin", runner), MacPlatform)
    assert get_platform("Windows", runner).name == "windows"


# --- Windows ---------------------------------------------------------------------------
def test_windows_hardware_probe_parses_the_cim_report() -> None:
    runner = FakeRunner({"powershell": ok(json.dumps(WINDOWS_PROBE))})

    facts = WindowsPlatform(runner).probe_hardware()

    assert facts.cpu_name == "Intel(R) Core(TM) Ultra 7 155H"
    assert (facts.cpu_cores, facts.cpu_threads) == (16, 22)
    assert facts.ram_total_gb == 16.0
    assert facts.ram_speed_mts == 3200
    assert [gpu.name for gpu in facts.gpus] == [
        "Intel(R) Arc(TM) Graphics",
        "NVIDIA GeForce RTX 4060 Laptop GPU",
    ]
    assert facts.machine_model == "ACME Laptop 15-zz1000"
    assert facts.serial_number == "5CD1234XYZ"
    assert facts.memory_modules[0].part == "RAM-PART-0001"
    assert facts.on_ac_power is True
    assert runner.calls[0][:3] == ["powershell", "-NoProfile", "-NonInteractive"]


def test_windows_firewall_blocks_both_directions_for_each_binary() -> None:
    runner = FakeRunner({"netsh": ok()})
    binaries = [Path(r"C:\lab\engines\cuda\llama-server.exe")]

    WindowsPlatform(runner).block_network(binaries)

    calls = runner.calls_to("netsh")
    assert calls[0][-1] == "name=edge-smith"  # old rules removed first
    assert "delete" in calls[0]
    added = [call for call in calls if "add" in call]
    assert {next(a for a in call if a.startswith("dir=")) for call in added} == {
        "dir=in",
        "dir=out",
    }
    assert all(rf"program={binaries[0]}" in call for call in added)
    assert all("action=block" in call for call in added)


def test_windows_firewall_rule_count_is_language_independent() -> None:
    output = (
        "\nNom de la règle :   edge-smith\n----------------------------------\nActivé : Oui\n"
        "\nNom de la règle :   edge-smith\n----------------------------------\nActivé : Oui\n"
    )
    runner = FakeRunner({"netsh": ok(output)})

    assert WindowsPlatform(runner).firewall_rule_count() == 2


def test_windows_restrict_to_owner_removes_inherited_permissions(tmp_path: Path) -> None:
    runner = FakeRunner({"icacls": ok()})
    key = write_file(tmp_path / "api.key", "secret")

    WindowsPlatform(runner, environ={"USERNAME": "alice"}).restrict_to_owner(key)

    call = runner.calls_to("icacls")[0]
    assert call[1] == str(key)
    assert "/inheritance:r" in call
    assert "alice:F" in call


# --- Linux -----------------------------------------------------------------------------
def test_linux_hardware_probe_reads_proc_and_sysfs(tmp_path: Path) -> None:
    write_file(
        tmp_path / "proc" / "cpuinfo",
        "processor\t: 0\nmodel name\t: AMD Ryzen 7 7840U\nprocessor\t: 1\n"
        "model name\t: AMD Ryzen 7 7840U\n",
    )
    write_file(tmp_path / "proc" / "meminfo", "MemTotal:       32617320 kB\n")
    write_file(tmp_path / "sys" / "class" / "dmi" / "id" / "sys_vendor", "LENOVO\n")
    write_file(tmp_path / "sys" / "class" / "dmi" / "id" / "product_name", "21K5\n")
    write_file(tmp_path / "sys" / "class" / "power_supply" / "AC" / "online", "1\n")

    facts = LinuxPlatform(FakeRunner(), fs_root=tmp_path).probe_hardware()

    assert facts.cpu_name == "AMD Ryzen 7 7840U"
    assert facts.cpu_threads == 2
    assert facts.ram_total_gb == pytest.approx(31.1, abs=0.1)
    assert facts.machine_model == "LENOVO 21K5"
    assert facts.on_ac_power is True


def test_linux_has_no_per_program_firewall() -> None:
    assert LinuxPlatform(FakeRunner()).firewall_support is FirewallSupport.NONE


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_posix_restrict_to_owner_sets_mode_600(tmp_path: Path) -> None:
    key = write_file(tmp_path / "api.key", "secret")
    os.chmod(key, 0o644)  # noqa: PTH101 - explicit permission set-up for the test
    platform = LinuxPlatform(FakeRunner())

    platform.restrict_to_owner(key)

    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert platform.is_owner_only(key)


# --- macOS -----------------------------------------------------------------------------
def test_macos_hardware_probe_uses_sysctl() -> None:
    values = {
        "machdep.cpu.brand_string": "Apple M2",
        "hw.physicalcpu": "8",
        "hw.logicalcpu": "8",
        "hw.memsize": str(16 * 1024**3),
        "hw.model": "Mac14,2",
    }

    def sysctl(args: Sequence[str]) -> CommandResult:
        return ok(values[args[-1]])

    facts = MacPlatform(FakeRunner({"sysctl": sysctl})).probe_hardware()

    assert facts.cpu_name == "Apple M2"
    assert facts.ram_total_gb == 16.0
    assert facts.machine_model == "Mac14,2"
    assert [gpu.name for gpu in facts.gpus] == ["Apple M2 (integrated)"]


ICACLS_PRIVATE = (
    "C:\\lab\\private\\api.key LAPTOP\\alice:(F)\n"
    "                          NT AUTHORITY\\SYSTEM:(F)\n"
    "                          BUILTIN\\Administrateurs:(I)(F)\n\n"
    "Successfully processed 1 files; Failed processing 0 files\n"
)
ICACLS_SHARED = ICACLS_PRIVATE.replace("NT AUTHORITY\\SYSTEM:(F)", "BUILTIN\\Users:(RX)")


@pytest.mark.parametrize(("output", "expected"), [(ICACLS_PRIVATE, True), (ICACLS_SHARED, False)])
def test_windows_owner_only_check_reads_icacls(output: str, expected: bool) -> None:
    runner = FakeRunner({"icacls": ok(output)})
    platform = WindowsPlatform(runner, environ={"USERNAME": "alice"})

    assert platform.is_owner_only(Path("C:\\lab\\private\\api.key")) is expected
