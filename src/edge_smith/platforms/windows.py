"""Windows adapter: CIM hardware queries, NTFS permissions (icacls), Windows Firewall (netsh)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from edge_smith.errors import CommandError
from edge_smith.hardware.facts import GpuInfo, HardwareFacts, MemoryModule
from edge_smith.platforms.base import FIREWALL_GROUP, FirewallSupport, Platform

# A fixed script: nothing from the outside is interpolated into it.
_PROBE_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$os = Get-CimInstance Win32_OperatingSystem
$product = Get-CimInstance Win32_ComputerSystemProduct
$bios = Get-CimInstance Win32_BIOS
$ram = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object {
  @{ slot = $_.DeviceLocator; bytes = [int64]$_.Capacity; part = "$($_.PartNumber)";
     speed = $_.ConfiguredClockSpeed } })
$gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object {
  @{ name = $_.Name; driver = $_.DriverVersion } })
$battery = Get-CimInstance -Namespace root\wmi -ClassName BatteryStatus
$onAc = if ($battery) { -not [bool]($battery | Where-Object { $_.Discharging }) } else { $true }
@{ cpu = @{ name = $cpu.Name; cores = $cpu.NumberOfCores;
           threads = $cpu.NumberOfLogicalProcessors }
   machine = @{ vendor = $product.Vendor; model = $product.Name; serial = $bios.SerialNumber }
   ram = $ram; gpus = $gpus; on_ac = $onAc; os = "$($os.Caption) $($os.Version)"
} | ConvertTo-Json -Depth 4 -Compress
"""

# Principals that may legitimately keep access to a private file (English and French).
_SYSTEM_PRINCIPALS = re.compile(
    r"^(NT AUTHORITY\\SYSTEM|AUTORITE NT\\Syst[eè]me|BUILTIN\\Administrators|"
    r"BUILTIN\\Administrateurs)$",
    re.IGNORECASE,
)
# One access entry per line: "<principal>:(<rights>)"; principals may contain spaces.
_ACE = re.compile(r"^\s*(.+?):\(")
_RULE_SEPARATOR = re.compile(r"^-{10,}\s*$", re.MULTILINE)


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


class WindowsPlatform(Platform):
    """Windows 10 and 11."""

    name = "windows"
    executable_suffix = ".exe"
    firewall_support = FirewallSupport.FULL

    # --- files -------------------------------------------------------------------------
    def restrict_to_owner(self, path: Path) -> None:
        """Remove inherited permissions and grant full control to the current user only."""
        grant = "(OI)(CI)F" if path.is_dir() else "F"
        user = self._environ.get("USERNAME", "")
        self._runner.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:{grant}"]
        ).check()

    def is_owner_only(self, path: Path) -> bool:
        """Return True when only the user, SYSTEM and Administrators have access."""
        result = self._runner.run(["icacls", str(path)]).check()
        user = self._environ.get("USERNAME", "").lower()
        for line in result.stdout.replace(str(path), "", 1).splitlines():
            match = _ACE.match(line)
            if not match:
                continue
            principal = match.group(1).strip()
            if principal.lower().split("\\")[-1] != user and not _SYSTEM_PRINCIPALS.match(
                principal
            ):
                return False
        return True

    # --- firewall ----------------------------------------------------------------------
    def block_network(self, executables: Sequence[Path]) -> None:
        """Replace edge-smith rules by inbound and outbound block rules for each binary.

        Requires an administrator terminal.

        Raises:
            CommandError: When a rule cannot be created (usually: not administrator).
        """
        self.unblock_network()
        for executable in executables:
            for direction in ("in", "out"):
                result = self._runner.run(
                    [
                        "netsh",
                        "advfirewall",
                        "firewall",
                        "add",
                        "rule",
                        f"name={FIREWALL_GROUP}",
                        f"dir={direction}",
                        "action=block",
                        f"program={executable}",
                        "enable=yes",
                        "profile=any",
                    ]
                )
                if not result.ok:
                    raise CommandError(
                        "Could not create the firewall rule; run the command from an "
                        f"administrator terminal. {result.stdout.strip()} {result.stderr}"
                    )

    def unblock_network(self) -> None:
        """Delete every rule named ``edge-smith`` (no error when there is none)."""
        self._runner.run(
            ["netsh", "advfirewall", "firewall", "delete", "rule", f"name={FIREWALL_GROUP}"]
        )

    def firewall_rule_count(self) -> int:
        """Count edge-smith rules; works whatever the display language of Windows."""
        result = self._runner.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={FIREWALL_GROUP}"]
        )
        return len(_RULE_SEPARATOR.findall(result.stdout)) if result.ok else 0

    # --- hardware ----------------------------------------------------------------------
    def probe_hardware(self) -> HardwareFacts:
        """Query CIM through Windows PowerShell (always present on Windows 10 and 11)."""
        result = self._runner.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PROBE_SCRIPT],
            timeout=120,
        ).check()
        return _facts_from_probe(json.loads(result.stdout))


def _facts_from_probe(data: Mapping[str, Any]) -> HardwareFacts:
    cpu = data.get("cpu") or {}
    machine = data.get("machine") or {}
    ram = [module for module in data.get("ram") or [] if module]
    total_bytes = sum(int(module.get("bytes") or 0) for module in ram)
    model = " ".join(part for part in (_text(machine.get("vendor")), _text(machine.get("model"))))
    return HardwareFacts(
        os=_text(data.get("os")),
        cpu_name=_text(cpu.get("name")),
        cpu_cores=cpu.get("cores"),
        cpu_threads=cpu.get("threads"),
        ram_total_gb=round(total_bytes / 1024**3, 1) if total_bytes else None,
        ram_speed_mts=ram[0].get("speed") if ram else None,
        gpus=[
            GpuInfo(_text(gpu.get("name")), driver=_text(gpu.get("driver")) or None)
            for gpu in data.get("gpus") or []
            if gpu and gpu.get("name")
        ],
        machine_model=model.strip() or None,
        serial_number=_text(machine.get("serial")) or None,
        memory_modules=[
            MemoryModule(
                _text(module.get("slot")),
                round(int(module.get("bytes") or 0) / 1024**3),
                _text(module.get("part")),
            )
            for module in ram
        ],
        on_ac_power=data.get("on_ac"),
    )
