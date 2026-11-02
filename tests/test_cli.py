"""Tests for edge_smith.cli and edge_smith.app: commands wired to real modules and fake systems."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from edge_smith import __version__
from edge_smith.app import EdgeSmith
from edge_smith.cli import build_parser, main, placement_from_args
from edge_smith.hardware.facts import GpuInfo, HardwareFacts
from edge_smith.paths import ProjectPaths
from edge_smith.platforms.base import FirewallSupport, Platform
from edge_smith.process import CommandResult
from tests.fakes import FakeRunner, ok

FACTS = HardwareFacts(
    os="Microsoft Windows 11 Home 10.0.26200",
    cpu_name="Intel CPU",
    cpu_threads=12,
    gpus=[GpuInfo("NVIDIA GeForce RTX 4060 Laptop GPU")],
    machine_model="ACME Laptop 15",
    serial_number="SERIAL42",
)


class FakePlatform(Platform):
    name = "windows"
    executable_suffix = ".exe"
    firewall_support = FirewallSupport.FULL

    def probe_hardware(self) -> HardwareFacts:
        return FACTS


class Output:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, text: str) -> None:
        self.lines.append(text)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def make_app(project: ProjectPaths, out: Output, runner: FakeRunner | None = None) -> EdgeSmith:
    runner = runner or FakeRunner(
        {"nvidia-smi": ok("NVIDIA GeForce RTX 4060 Laptop GPU, 4096, 560.94\n")}
    )
    return EdgeSmith(
        paths=project,
        runner=runner,
        platform=FakePlatform(runner, environ={}, socket_source=list),
        out=out,
        environ={"USERNAME": "alicedoe"},
        hostname="ALICE-LAPTOP",
        home=Path("/home/alicedoe"),
        clock=lambda: date(2026, 11, 2),
    )


def run(
    project: ProjectPaths, argv: Sequence[str], runner: FakeRunner | None = None
) -> tuple[int, str]:
    out = Output()
    code = main(list(argv), app_factory=lambda: make_app(project, out, runner), out=out)
    return code, out.text


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_every_documented_command_parses() -> None:
    parser = build_parser()
    commands = [
        ["init"],
        ["hardware"],
        ["engines", "install", "cuda", "--force"],
        ["engines", "list"],
        ["engines", "devices", "vulkan"],
        ["models", "download", "gemma4-e2b"],
        ["models", "verify"],
        ["models", "list"],
        ["datasets", "prepare"],
        ["bench", "speed", "gemma4-e2b:Q4_K_M", "--engine", "cuda", "--devices", "CUDA0"],
        ["bench", "fidelity", "gemma4-e2b:Q4_K_M", "--reference", "gemma4-e2b:Q8_0"],
        ["sweep", "vulkan-gpu-igpu-cpu"],
        ["report"],
        ["security", "audit", "--deep"],
        ["security", "harden-firewall", "--remove"],
        ["security", "install-hook"],
        ["guard", "--staged"],
        ["quickstart", "--dry-run"],
    ]
    for command in commands:
        assert parser.parse_args(command).handler, command


def test_placement_options_become_a_placement() -> None:
    args = build_parser().parse_args(
        [
            "bench",
            "speed",
            "m:Q4_K_M",
            "--devices",
            "CUDA0,Vulkan0",
            "--tensor-split",
            "3,1",
            "--ngl",
            "20",
            "--threads",
            "8",
            "--override-tensor",
            "ffn_.*=CPU",
            "--flash-attn",
            "on",
        ]
    )

    placement = placement_from_args(args)

    assert placement.devices == ("CUDA0", "Vulkan0")
    assert placement.tensor_split == (3.0, 1.0)
    assert placement.n_gpu_layers == 20
    assert placement.threads == 8
    assert placement.override_tensor == ("ffn_.*=CPU",)
    assert placement.flash_attn is True


def test_hardware_writes_private_inventory_and_public_summary(project: ProjectPaths) -> None:
    code, text = run(project, ["hardware"])

    assert code == 0
    private = json.loads((project.private_dir / "hardware-full.json").read_text())
    assert private["hostname"] == "ALICE-LAPTOP"
    summaries = list((project.results_dir / "hardware").glob("*.json"))
    assert len(summaries) == 1
    published = summaries[0].read_text()
    assert summaries[0].stem.startswith("machine-")
    for secret in ("ALICE-LAPTOP", "ACME Laptop", "SERIAL42", "alicedoe"):
        assert secret not in published
    assert "RTX 4060" in published


def test_init_creates_alias_api_key_and_hook(project: ProjectPaths) -> None:
    (project.root / ".git" / "hooks").mkdir(parents=True)
    runner = FakeRunner({"icacls": ok()})

    code, _ = run(project, ["init"], runner)

    assert code == 0
    assert (project.private_dir / "machine.toml").is_file()
    assert len((project.private_dir / "api.key").read_text().strip()) >= 32
    assert (project.root / ".git" / "hooks" / "pre-commit").is_file()
    commit_msg = project.root / ".git" / "hooks" / "commit-msg"
    assert "scripts/commit_conventions.py" in commit_msg.read_text(encoding="utf-8")


def test_report_is_written_to_the_results_directory(project: ProjectPaths) -> None:
    code, text = run(project, ["report"])

    assert code == 0
    assert "No results yet" in (project.results_dir / "REPORT.md").read_text()


def test_expected_errors_are_one_line_messages(project: ProjectPaths) -> None:
    code, text = run(project, ["bench", "speed", "nope:Q4_K_M"])

    assert code == 2
    assert text.startswith("error: ")
    assert "Traceback" not in text


def test_guard_blocks_a_commit_without_echoing_the_secret(project: ProjectPaths) -> None:
    def git(args: Sequence[str]) -> CommandResult:
        if "diff" in args:
            return ok("notes.md")
        if "show" in args:
            return ok("compiled on ALICE-LAPTOP")
        return ok()

    code, text = run(project, ["guard", "--staged"], FakeRunner({"git": git}))

    assert code == 1
    assert "notes.md:1" in text
    assert "<host>" in text
    assert "ALICE-LAPTOP" not in text


def test_quickstart_dry_run_lists_the_steps(project: ProjectPaths) -> None:
    code, text = run(project, ["quickstart", "--dry-run"])

    assert code == 0
    for step in ("hardware", "engines install", "models download", "bench speed", "report"):
        assert step in text


def test_results_mine_lists_only_this_machines_files(project: ProjectPaths) -> None:
    code, _ = run(project, ["hardware"])
    alias = next((project.results_dir / "hardware").glob("*.json")).stem
    (project.results_dir / "speed").mkdir()
    (project.results_dir / "speed" / f"{alias}.jsonl").write_text("{}\n")
    (project.results_dir / "speed" / "machine-other.jsonl").write_text("{}\n")

    code, text = run(project, ["results", "mine"])

    assert code == 0
    assert text.splitlines() == [f"hardware/{alias}.json", f"speed/{alias}.jsonl"]


def test_a_model_is_hashed_once_per_session(
    project: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    from edge_smith.models.lockfile import ModelLock

    model = project.models_dir / "m" / "m-Q4_K_M.gguf"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"weights")
    app = make_app(project, Output())
    app.lock.record(model, "ggml-org/m")
    calls: list[Path] = []
    original = ModelLock.verify

    def counting_verify(self: ModelLock, path: Path) -> object:
        calls.append(path)
        return original(self, path)

    monkeypatch.setattr(ModelLock, "verify", counting_verify)

    app.verified_model("m:Q4_K_M")
    app.verified_model("m:Q4_K_M")

    assert calls == [model]
