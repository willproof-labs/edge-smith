"""End-to-end flows through the application, with every outside system faked.

Each test drives :class:`edge_smith.app.EdgeSmith` the way the command line does: install an
engine from a (fake) GitHub release, download a (fake) model, measure, sweep, report and
audit. Only the boundaries are fake: llama.cpp tools, Hugging Face, GitHub and git.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from edge_smith.app import EdgeSmith
from edge_smith.benchmarks.memory import MemoryPeak
from edge_smith.engines.llama_cpp import Placement
from edge_smith.engines.release import Release, ReleaseAsset
from edge_smith.errors import EngineError
from edge_smith.hardware.facts import HardwareFacts
from edge_smith.models.downloader import Snapshot
from edge_smith.paths import ProjectPaths
from edge_smith.platforms.base import FirewallSupport, Platform
from edge_smith.process import CommandResult
from tests.conftest import write_file
from tests.fakes import FakeRunner, ok

KLD_OUTPUT = (
    "Mean PPL(Q) : 15.1 ± 0.1\nMean    KLD:   0.0218 ±   0.0002\nSame top p: 94.5 ± 0.1 %\n"
)
DEVICES = (
    "Available devices:\n  Vulkan0: NVIDIA GeForce RTX 4060 Laptop GPU (4096 MiB, 3434 MiB free)\n"
)


def zipped(names: Sequence[str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, b"MZ")
    return buffer.getvalue()


class FakeReleases:
    def __init__(self) -> None:
        tools = ["llama-bench.exe", "llama-cli.exe", "llama-perplexity.exe", "llama-server.exe"]
        self.files = {"llama-b12017-bin-win-vulkan-x64.zip": zipped(tools)}

    def get_release(self, repo: str, tag: str) -> Release:
        assets = tuple(
            ReleaseAsset(
                name, f"https://github.com/{name}", f"sha256:{hashlib.sha256(data).hexdigest()}"
            )
            for name, data in self.files.items()
        )
        return Release("b12017", assets)

    def download(self, item: ReleaseAsset, destination: Path) -> None:
        destination.write_bytes(self.files[item.name])


class FakeHub:
    def snapshot(
        self, repo: str, revision: str | None, patterns: tuple[str, ...], destination: Path
    ) -> Snapshot:
        files = []
        for quant in ("Q4_K_M", "Q8_0"):
            path = destination / f"gemma-4-E2B-it-{quant}.gguf"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(quant.encode())
            files.append(path)
        return Snapshot("abc123", files)

    def download_file(self, repo: str, filename: str, repo_type: str, destination: Path) -> Path:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("wikitext-2-raw/wiki.test.raw", " = Title = \n")
        destination.mkdir(parents=True, exist_ok=True)
        (destination / filename).write_bytes(buffer.getvalue())
        return destination / filename


class FixedMemory:
    def start(self) -> None:
        pass

    def stop(self) -> MemoryPeak:
        return MemoryPeak(1800, 600, 1700)


class WindowsLike(Platform):
    name = "windows"
    executable_suffix = ".exe"
    firewall_support = FirewallSupport.FULL

    def __init__(self, runner: FakeRunner) -> None:
        super().__init__(runner, environ={}, socket_source=list)
        self.blocked: list[Path] = []

    def probe_hardware(self) -> HardwareFacts:
        return HardwareFacts(os="Windows 11", cpu_name="cpu")

    def block_network(self, executables: Sequence[Path]) -> None:
        self.blocked = list(executables)

    def firewall_rule_count(self) -> int:
        return 2 * len(self.blocked)

    def is_owner_only(self, path: Path) -> bool:
        return True


def llama_bench(args: Sequence[str]) -> CommandResult:
    rows = [
        {"build_number": 12017, "n_prompt": 512, "n_gen": 0, "avg_ts": 700.0, "stddev_ts": 1.0},
        {"build_number": 12017, "n_prompt": 0, "n_gen": 128, "avg_ts": 35.0, "stddev_ts": 0.2},
    ]
    return ok("\n".join(json.dumps(row) for row in rows))


def llama_perplexity(args: Sequence[str]) -> CommandResult:
    if "--kl-divergence" in args:
        return ok(stderr=KLD_OUTPUT)
    Path(args[args.index("--kl-divergence-base") + 1]).write_bytes(b"logits")
    return ok(stderr="Final estimate: PPL = 14.9 +/- 0.1\n")


def llama_cli(args: Sequence[str]) -> CommandResult:
    return ok(DEVICES) if "--list-devices" in args else ok(stderr="version: 12017 (abc)\n")


class Output(list[str]):
    def __call__(self, line: str) -> None:
        self.append(line)


@pytest.fixture
def lab(project: ProjectPaths) -> tuple[EdgeSmith, Output, WindowsLike]:
    runner = FakeRunner(
        {
            "llama-bench": llama_bench,
            "llama-perplexity": llama_perplexity,
            "llama-cli": llama_cli,
            "git": ok(),
        }
    )
    platform = WindowsLike(runner)
    out = Output()
    app = EdgeSmith(
        paths=project,
        runner=runner,
        platform=platform,
        out=out,
        environ={"USERNAME": "alicedoe"},
        hostname="ALICE-LAPTOP",
        home=Path("/home/alicedoe"),
        clock=lambda: date(2026, 11, 2),
        hub=FakeHub(),
        release_source=FakeReleases(),
        memory_probe=FixedMemory(),
    )
    return app, out, platform


def test_complete_first_session(lab: tuple[EdgeSmith, Output, WindowsLike]) -> None:
    app, out, platform = lab

    assert app.engines_install(["vulkan"]) == 0
    assert app.engines_devices("vulkan") == 0
    assert app.harden_firewall() == 0
    assert app.models_download(["gemma4-e2b"]) == 0
    assert app.models_verify() == 0
    assert app.datasets_prepare() == 0
    assert app.bench_speed("gemma4-e2b:Q4_K_M", "vulkan", Placement(devices=("Vulkan0",))) == 0
    assert (
        app.bench_fidelity(
            "gemma4-e2b:Q4_K_M",
            "gemma4-e2b:Q8_0",
            "vulkan",
            Placement(devices=("Vulkan0",)),
            chunks=20,
        )
        == 0
    )
    assert app.report() == 0

    report = (app.paths.results_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "| vulkan |" in report and "★" in report
    assert len(platform.blocked) == 4
    text = "\n".join(out)
    assert "vulkan     installed (b12017)" in text
    assert "Vulkan0    NVIDIA GeForce RTX 4060 Laptop GPU (4096 MiB)" in text
    assert "generation 35.0 t/s" in text
    assert "VRAM peak 1800 MB (run processes 1700 MB)" in text
    assert "mean KLD 0.0218" in text


def test_sweep_from_the_repository_runs_and_reports(
    lab: tuple[EdgeSmith, Output, WindowsLike],
) -> None:
    app, out, _ = lab
    app.engines_install(["vulkan"])
    app.models_download(["gemma4-e2b"])

    assert app.sweep("vulkan-gpu-igpu-cpu") == 0

    records = app.store.records("speed")
    assert len(records) == 9  # dgpu, igpu, 3 x cpu, 3 x split, ffn-on-cpu
    assert all(r.notes == "sweep vulkan-gpu-igpu-cpu" for r in records)
    assert (app.paths.results_dir / "REPORT.md").is_file()


def test_engines_list_shows_installed_release(lab: tuple[EdgeSmith, Output, WindowsLike]) -> None:
    app, out, _ = lab
    app.engines_install(["vulkan"])
    out.clear()

    assert app.engines_list() == 0

    assert any(line.startswith("vulkan") and "b12017" in line for line in out)
    assert any(line.startswith("cuda") and "not installed" in line for line in out)


def test_quickstart_stops_at_the_first_failing_step(
    lab: tuple[EdgeSmith, Output, WindowsLike], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, out, _ = lab

    def unreachable(source: object, repo: str, tag: str) -> Release:
        raise EngineError("Cannot read release latest: network down")

    monkeypatch.setattr(FakeReleases, "get_release", unreachable)

    assert app.quickstart() == 1
    assert out[0].startswith("[1/7] edge-smith hardware")
    assert any("network down" in line for line in out)
    assert not any(line.startswith("[3/7]") for line in out)


def test_models_verify_reports_a_modified_file(lab: tuple[EdgeSmith, Output, WindowsLike]) -> None:
    app, out, _ = lab
    app.models_download(["gemma4-e2b"])
    (app.paths.models_dir / "gemma4-e2b" / "gemma-4-E2B-it-Q8_0.gguf").write_bytes(b"changed")
    out.clear()

    assert app.models_verify() == 1
    assert any(line.startswith("FAIL") and "Q8_0" in line for line in out)


def test_models_verify_ignores_the_hub_cache(
    lab: tuple[EdgeSmith, Output, WindowsLike],
) -> None:
    """Ten warnings about the hub's metadata hid the real one (#59).

    Given downloaded models, the hub's cache and a stray file, when the models are
    verified, then only the stray file is reported.
    """
    app, out, _ = lab
    app.models_download(["gemma4-e2b"])
    model_dir = app.paths.models_dir / "gemma4-e2b"
    write_file(model_dir / ".cache" / "huggingface" / "CACHEDIR.TAG")
    write_file(model_dir / "stray.gguf")
    out.clear()

    assert app.models_verify() == 0

    assert [line.split()[0] for line in out] == ["OK", "OK", "WARN"]
    assert "stray.gguf" in out[-1]


def test_audit_after_set_up_has_no_failure(lab: tuple[EdgeSmith, Output, WindowsLike]) -> None:
    app, out, _ = lab
    (app.paths.root / ".git" / "hooks").mkdir(parents=True)
    app.init()
    app.engines_install(["vulkan"])
    app.harden_firewall()
    app.models_download(["gemma4-e2b"])
    out.clear()

    code = app.security_audit(deep=True)

    assert code == 0, "\n".join(out)
    assert not any(line.startswith("[FAIL]") for line in out)


def silent_llama_cli(args: Sequence[str]) -> CommandResult:
    """A release build compiled without the git history: it calls itself build 0."""
    return ok(DEVICES) if "--list-devices" in args else ok(stderr="version: 0 (unknown)\n")


def test_records_name_the_installed_release_when_the_build_cannot(
    lab: tuple[EdgeSmith, Output, WindowsLike],
) -> None:
    app, _, _ = lab
    assert isinstance(app.runner, FakeRunner)
    app.runner.responses["llama-cli"] = silent_llama_cli
    app.engines_install(["vulkan"])
    app.models_download(["gemma4-e2b"])
    app.datasets_prepare()
    placement = Placement(devices=("Vulkan0",))

    app.bench_speed("gemma4-e2b:Q4_K_M", "vulkan", placement)
    app.bench_fidelity("gemma4-e2b:Q4_K_M", "gemma4-e2b:Q8_0", "vulkan", placement, chunks=20)

    records = [*app.store.records("speed"), *app.store.records("fidelity")]
    assert {record.engine_version for record in records} == {"b12017"}
    assert {record.engine_version_source for record in records} == {"install-manifest"}
