"""Tests for the peak-memory probe and the GitHub release client."""

from __future__ import annotations

import io
import json
import time
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from edge_smith.benchmarks.memory import MemoryPeak, NoMemoryProbe, PollingMemoryProbe
from edge_smith.engines.release import GitHubReleaseSource, ReleaseAsset
from edge_smith.errors import EngineError
from edge_smith.hardware.nvidia import NvidiaSmi
from edge_smith.process import CommandResult
from tests.fakes import FakeRunner, ok


# --- memory probe --------------------------------------------------------------------------
def test_probe_reports_the_peak_increase_over_the_baseline() -> None:
    vram = [1000, 1500, 2600, 1200]  # baseline first, then samples during the run
    ram = [4000, 4300, 4100, 4100]
    calls = {"nvidia": 0, "ram": 0}

    def nvidia(args: Sequence[str]) -> CommandResult:
        if "--query-gpu=memory.used" not in args:
            return ok("")  # no process on the GPU
        calls["nvidia"] += 1
        return ok(f"{vram[min(calls['nvidia'], len(vram)) - 1]}\n")

    def ram_reader() -> int:
        calls["ram"] += 1
        return ram[min(calls["ram"], len(ram)) - 1]

    probe = PollingMemoryProbe(
        NvidiaSmi(FakeRunner({"nvidia-smi": nvidia})), interval=0.001, ram_reader=ram_reader
    )

    probe.start()
    deadline = time.monotonic() + 10
    while calls["nvidia"] < len(vram) and time.monotonic() < deadline:
        time.sleep(0.005)  # wait for every sample, whatever the timer resolution
    peak = probe.stop()

    assert (peak.vram_mb, peak.ram_mb) == (1600, 300)


def test_probe_without_nvidia_reports_unknown_vram() -> None:
    probe = PollingMemoryProbe(NvidiaSmi(FakeRunner()), interval=0.001, ram_reader=lambda: 100)

    probe.start()
    peak = probe.stop()

    assert peak.vram_mb is None
    assert peak.process_vram_mb is None
    assert peak.ram_mb == 0


def test_nvidia_reports_vram_per_process() -> None:
    """#12: [N/A] is what nvidia-smi prints when the driver hides it (Windows WDDM)."""
    runner = FakeRunner({"nvidia-smi": ok("4120, 512\n7788, [N/A]\n")})

    assert NvidiaSmi(runner).process_memory_mb() == {4120: 512, 7788: None}
    assert "--query-compute-apps=pid,used_memory" in runner.calls[0]


def test_a_process_on_two_gpus_counts_both() -> None:
    """#12: one hidden value hides the total, never a partial sum."""
    answer = "4120, 512\n4120, 256\n7788, 32\n7788, [N/A]\n"
    usage = NvidiaSmi(FakeRunner({"nvidia-smi": ok(answer)})).process_memory_mb()

    assert usage == {4120: 768, 7788: None}


def test_nvidia_without_tooling_reports_no_process_memory() -> None:
    assert NvidiaSmi(FakeRunner()).process_memory_mb() is None


def run_probe(apps: Sequence[str], run_pids: set[int]) -> MemoryPeak:
    """Sample every answer of --query-compute-apps once, then stop."""
    answers = {"apps": 0}

    def nvidia(args: Sequence[str]) -> CommandResult:
        if "--query-gpu=memory.used" in args:
            return ok("1000\n")
        answers["apps"] += 1
        return ok(apps[min(answers["apps"], len(apps)) - 1])

    probe = PollingMemoryProbe(
        NvidiaSmi(FakeRunner({"nvidia-smi": nvidia})),
        interval=0.001,
        ram_reader=lambda: 100,
        run_pids=lambda: run_pids,
    )
    probe.start()
    deadline = time.monotonic() + 10
    while answers["apps"] < len(apps) and time.monotonic() < deadline:
        time.sleep(0.005)
    return probe.stop()


def test_probe_reports_the_peak_vram_of_the_runs_processes() -> None:
    """#12: another program on the GPU (pid 99) does not count."""
    apps = ["99, 5000\n", "10, 300\n99, 5000\n", "10, 900\n99, 5000\n", "10, 600\n99, 5000\n"]

    assert run_probe(apps, run_pids={10}).process_vram_mb == 900


def test_process_vram_is_zero_when_the_run_stays_off_the_gpu() -> None:
    """#12: a run on the CPU or on an integrated GPU has no NVIDIA process."""
    assert run_probe(["99, 5000\n", "99, 5000\n"], run_pids={10}).process_vram_mb == 0


def test_process_vram_is_unknown_when_the_driver_hides_it() -> None:
    """#12: one hidden sample is enough to make the peak unknown, never a guess."""
    apps = ["10, 300\n", "10, [N/A]\n", "10, 200\n"]

    assert run_probe(apps, run_pids={10}).process_vram_mb is None


def test_no_memory_probe_measures_nothing() -> None:
    probe = NoMemoryProbe()
    probe.start()

    assert probe.stop() == MemoryPeak(None, None, None)


# --- GitHub releases -----------------------------------------------------------------------
class FakeResponse(io.BytesIO):
    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def test_release_metadata_is_parsed_and_the_token_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[urllib.request.Request] = []
    payload = {
        "tag_name": "b12017",
        "assets": [
            {
                "name": "llama-b12017-bin-win-cpu-x64.zip",
                "browser_download_url": "https://github.com/x.zip",
                "digest": "sha256:" + "a" * 64,
            }
        ],
    }

    def urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
        seen.append(request)
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    release = GitHubReleaseSource({"GITHUB_TOKEN": "t0ken"}).get_release(
        "ggml-org/llama.cpp", "latest"
    )

    assert release.tag == "b12017"
    assert release.assets[0].digest == "sha256:" + "a" * 64
    assert seen[0].full_url == "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
    assert seen[0].get_header("Authorization") == "Bearer t0ken"


def test_a_pinned_tag_uses_the_tags_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    urls: list[str] = []

    def urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
        urls.append(request.full_url)
        return FakeResponse(b'{"tag_name": "b6990", "assets": []}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    GitHubReleaseSource({}).get_release("ggml-org/llama.cpp", "b6990")

    assert urls == ["https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b6990"]


def test_network_errors_become_engine_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def urlopen(*args: Any, **kwargs: Any) -> Any:
        raise OSError("unreachable")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    with pytest.raises(EngineError, match="unreachable"):
        GitHubReleaseSource({}).get_release("ggml-org/llama.cpp", "latest")


def test_downloads_stream_to_disk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
        assert "Authorization" not in request.headers  # the token never leaves api.github.com
        return FakeResponse(b"archive bytes")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    target = tmp_path / "a.zip"

    GitHubReleaseSource({"GITHUB_TOKEN": "t0ken"}).download(
        ReleaseAsset(
            "a.zip", "https://github.com/ggml-org/llama.cpp/releases/download/a.zip", None
        ),
        target,
    )

    assert target.read_bytes() == b"archive bytes"


@pytest.mark.parametrize(
    "url", ["http://github.com/a.zip", "https://evil.example/a.zip", "file:///etc/passwd"]
)
def test_downloads_outside_github_over_https_are_refused(url: str, tmp_path: Path) -> None:
    with pytest.raises(EngineError, match="Refusing"):
        GitHubReleaseSource({}).download(ReleaseAsset("a.zip", url, None), tmp_path / "a.zip")
