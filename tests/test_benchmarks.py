"""Tests for edge_smith.benchmarks: speed, fidelity, placement sweeps and Pareto fronts."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from edge_smith.benchmarks.fidelity import FidelityBenchmark
from edge_smith.benchmarks.memory import MemoryPeak
from edge_smith.benchmarks.pareto import pareto_front
from edge_smith.benchmarks.placement import PlacementSweep, SweepDefinition, load_sweep
from edge_smith.benchmarks.speed import SpeedBenchmark
from edge_smith.engines.llama_cpp import LlamaCppEngine, Placement
from edge_smith.errors import ConfigError
from edge_smith.models.registry import ModelRegistry
from edge_smith.paths import ProjectPaths
from edge_smith.process import CommandResult
from edge_smith.results.privacy import Redactor, SensitiveTerms
from edge_smith.results.store import ResultStore
from tests.conftest import write_file
from tests.fakes import FakeRunner, failed, ok

TODAY = date(2026, 11, 2)


class FixedMemoryProbe:
    def __init__(self) -> None:
        self.started = 0

    def start(self) -> None:
        self.started += 1

    def stop(self) -> MemoryPeak:
        return MemoryPeak(vram_mb=2100, ram_mb=900, process_vram_mb=1900)


def bench_output(pp: float = 800.0, tg: float = 40.0) -> str:
    rows = [
        {
            "build_number": 6990,
            "model_filename": "m.gguf",
            "n_prompt": 512,
            "n_gen": 0,
            "avg_ts": pp,
            "stddev_ts": 2.0,
        },
        {
            "build_number": 6990,
            "model_filename": "m.gguf",
            "n_prompt": 0,
            "n_gen": 128,
            "avg_ts": tg,
            "stddev_ts": 0.5,
        },
    ]
    return "\n".join(json.dumps(row) for row in rows)


def make_engine(project: ProjectPaths, runner: FakeRunner, name: str = "cuda") -> LlamaCppEngine:
    directory = project.engines_dir / name
    for tool in ("llama-bench", "llama-perplexity", "llama-cli"):
        write_file(directory / tool, b"")
    runner.responses.setdefault("llama-cli", ok(stderr="version: 6990 (abc)"))
    return LlamaCppEngine(name, directory, runner)


def make_store(project: ProjectPaths) -> ResultStore:
    return ResultStore(project.results_dir, Redactor(SensitiveTerms([])))


# --- speed ---------------------------------------------------------------------------------
def test_speed_benchmark_records_speed_and_memory(project: ProjectPaths) -> None:
    runner = FakeRunner({"llama-bench": ok(bench_output())})
    store = make_store(project)
    probe = FixedMemoryProbe()
    benchmark = SpeedBenchmark(store, "machine-a1b2c3", probe, clock=lambda: TODAY)

    record = benchmark.run(
        make_engine(project, runner), "gemma4-e2b:Q4_K_M", Path("m.gguf"), Placement()
    )

    assert record.kind == "speed"
    assert record.engine == "cuda"
    assert record.engine_version == "b6990"
    assert record.engine_version_source == "build"
    assert record.metrics["pp_tokens_per_s"] == 800.0
    assert record.metrics["tg_tokens_per_s"] == 40.0
    assert record.metrics["vram_peak_mb"] == 2100
    assert record.metrics["vram_process_peak_mb"] == 1900
    assert probe.started == 1
    assert store.records("speed") == [record]


def test_a_failed_run_is_recorded_as_such(project: ProjectPaths) -> None:
    runner = FakeRunner({"llama-bench": failed("CUDA error: out of memory")})
    benchmark = SpeedBenchmark(make_store(project), "machine-a1b2c3", FixedMemoryProbe())

    record = benchmark.run(make_engine(project, runner), "big:Q8_0", Path("m.gguf"), Placement())

    assert record.metrics["tg_tokens_per_s"] is None
    assert "out of memory" in record.notes


# --- fidelity ------------------------------------------------------------------------------
def test_fidelity_compares_a_quantization_to_its_reference(project: ProjectPaths) -> None:
    calls: list[list[str]] = []

    def perplexity(args: Sequence[str]) -> CommandResult:
        calls.append(list(args))
        if "--kl-divergence" in args:
            return ok(
                stderr="Mean PPL(Q) : 15.1 ± 0.1\nMean    KLD:   0.0218 ±   0.0002\n"
                "Same top p: 94.5 ±  0.06 %\n"
            )
        Path(args[args.index("--kl-divergence-base") + 1]).write_bytes(b"logits")
        return ok(stderr="Final estimate: PPL = 14.9 +/- 0.1\n")

    runner = FakeRunner({"llama-perplexity": perplexity})
    text = write_file(project.datasets_dir / "wiki.test.raw", "text")
    benchmark = FidelityBenchmark(
        make_store(project), "machine-a1b2c3", project.datasets_dir / "kld", clock=lambda: TODAY
    )
    engine = make_engine(project, runner)

    record = benchmark.compare(
        engine,
        candidate=("gemma4-e2b:Q4_K_M", Path("q4.gguf")),
        reference=("gemma4-e2b:Q8_0", Path("q8.gguf")),
        text_file=text,
        placement=Placement(),
        chunks=20,
    )
    benchmark.compare(
        engine,
        candidate=("gemma4-e2b:Q5_K_M", Path("q5.gguf")),
        reference=("gemma4-e2b:Q8_0", Path("q8.gguf")),
        text_file=text,
        placement=Placement(),
        chunks=20,
    )

    assert record.kind == "fidelity"
    assert record.metrics["kld"] == pytest.approx(0.0218)
    assert record.metrics["ppl"] == pytest.approx(15.1)
    assert record.metrics["same_top_p"] == pytest.approx(94.5)
    assert record.placement["reference"] == "gemma4-e2b:Q8_0"
    references = [call for call in calls if "--kl-divergence" not in call]
    assert len(references) == 1  # the reference logits are computed once, then reused
    assert "--chunks" in references[0]


def reference_runs(project: ProjectPaths, engines: Sequence[tuple[str, str]]) -> int:
    """Compare a Q4 with its Q8 reference once per (engine name, ``--version`` output)."""
    calls: list[list[str]] = []

    def perplexity(args: Sequence[str]) -> CommandResult:
        calls.append(list(args))
        if "--kl-divergence" in args:
            return ok(
                stderr="Mean PPL(Q) : 15.1 ± 0.1\nMean    KLD:   0.0218 ±   0.0002\n"
                "Same top p: 94.5 ±  0.06 %\n"
            )
        Path(args[args.index("--kl-divergence-base") + 1]).write_bytes(b"logits")
        return ok(stderr="Final estimate: PPL = 14.9 +/- 0.1\n")

    text = write_file(project.datasets_dir / "wiki.test.raw", "text")
    benchmark = FidelityBenchmark(
        make_store(project), "machine-a1b2c3", project.datasets_dir / "kld", clock=lambda: TODAY
    )
    for name, version in engines:
        runner = FakeRunner({"llama-perplexity": perplexity, "llama-cli": ok(stderr=version)})
        benchmark.compare(
            make_engine(project, runner, name),
            candidate=("gemma4-e2b:Q4_K_M", Path("q4.gguf")),
            reference=("gemma4-e2b:Q8_0", Path("q8.gguf")),
            text_file=text,
            placement=Placement(),
        )
    return len([call for call in calls if "--kl-divergence" not in call])


def test_each_engine_computes_its_own_reference(project: ProjectPaths) -> None:
    """#58: a CUDA record must not reuse the reference logits computed on the CPU."""
    engines = [("cpu", "version: 6990 (abc)"), ("cuda", "version: 6990 (abc)")]

    assert reference_runs(project, engines) == 2


def test_another_build_of_an_engine_computes_a_new_reference(project: ProjectPaths) -> None:
    engines = [("cuda", "version: 6990 (abc)"), ("cuda", "version: 7001 (def)")]

    assert reference_runs(project, engines) == 2


def test_a_reference_from_an_unknown_build_is_never_reused(project: ProjectPaths) -> None:
    """#58: two unknown builds may differ, so their logits are not shared."""
    engines = [("cuda", "version: 0 (unknown)"), ("cuda", "version: 0 (unknown)")]

    assert reference_runs(project, engines) == 2


def test_fidelity_records_keep_their_placement(project: ProjectPaths) -> None:
    """#80: without its devices, a run on one GPU looks like a run on another.

    Given a comparison on the second Vulkan device, when both records are published,
    then the reference and the candidate say which devices and layers they used.
    """
    store = make_store(project)
    benchmark = FidelityBenchmark(store, "machine-a1b2c3", project.datasets_dir / "kld")

    def perplexity(args: Sequence[str]) -> CommandResult:
        if "--kl-divergence" not in args:
            Path(args[args.index("--kl-divergence-base") + 1]).write_bytes(b"logits")
        return ok(stderr="Final estimate: PPL = 14.9 +/- 0.1\nMean    KLD:   0.02 ±   0.01\n")

    benchmark.compare(
        make_engine(project, FakeRunner({"llama-perplexity": perplexity}), "vulkan"),
        candidate=("gemma4-e2b:Q4_K_M", Path("q4.gguf")),
        reference=("gemma4-e2b:Q8_0", Path("q8.gguf")),
        text_file=write_file(project.datasets_dir / "wiki.test.raw", "text"),
        placement=Placement(devices=("Vulkan1",), n_gpu_layers=20),
    )

    records = store.records("fidelity")
    assert [record.model for record in records] == ["gemma4-e2b:Q8_0", "gemma4-e2b:Q4_K_M"]
    for record in records:
        assert record.placement["devices"] == ["Vulkan1"]
        assert record.placement["n_gpu_layers"] == 20
        assert record.placement["reference"] == "gemma4-e2b:Q8_0"


# --- placement sweeps ----------------------------------------------------------------------
SWEEP = """
name = "gpu-igpu"
description = "Split a model between the discrete GPU and the iGPU"
engines = ["vulkan"]
models = ["gemma4-e2b:Q4_K_M"]

[bench]
prompt = 256
generate = 64
reps = 2

[[placements]]
label = "dgpu"
devices = ["Vulkan0"]

[[placements]]
label = "split"
devices = ["Vulkan0", "Vulkan1"]
tensor_split = [[3, 1], [1, 1]]

[[placements]]
label = "cpu"
devices = ["none"]
n_gpu_layers = 0
threads = [4, 8]
"""


def test_sweep_files_expand_list_values_into_combinations(tmp_path: Path) -> None:
    sweep = load_sweep(write_file(tmp_path / "gpu-igpu.toml", SWEEP))

    labels = [label for label, _ in sweep.expanded_placements()]

    assert labels == [
        "dgpu",
        "split[tensor_split=3/1]",
        "split[tensor_split=1/1]",
        "cpu[threads=4]",
        "cpu[threads=8]",
    ]
    placements = dict(sweep.expanded_placements())
    assert placements["split[tensor_split=3/1]"].devices == ("Vulkan0", "Vulkan1")
    assert placements["cpu[threads=8]"].threads == 8
    assert (sweep.prompt, sweep.generate, sweep.reps) == (256, 64, 2)


def test_sweep_files_reject_unknown_options(tmp_path: Path) -> None:
    path = write_file(
        tmp_path / "bad.toml",
        'name = "x"\nengines = ["cuda"]\nmodels = ["m"]\n[[placements]]\nlabel = "a"\ngpus = 2\n',
    )

    with pytest.raises(ConfigError, match="gpus"):
        load_sweep(path)


def test_repository_sweeps_are_valid(project: ProjectPaths) -> None:
    files = sorted(project.sweeps_dir.glob("*.toml"))

    assert files, "at least one example sweep is shipped"
    for path in files:
        assert isinstance(load_sweep(path), SweepDefinition)


def test_sweep_runs_every_combination_and_continues_after_failures(
    project: ProjectPaths, tmp_path: Path
) -> None:
    def bench(args: Sequence[str]) -> CommandResult:
        if "none" in args:
            return failed("cpu too slow")
        return ok(bench_output())

    runner = FakeRunner({"llama-bench": bench})
    engine = make_engine(project, runner, name="vulkan")
    write_file(project.models_dir / "gemma4-e2b" / "gemma-4-E2B-it-Q4_K_M.gguf")
    speed = SpeedBenchmark(make_store(project), "machine-a1b2c3", FixedMemoryProbe())
    sweep = load_sweep(write_file(tmp_path / "gpu-igpu.toml", SWEEP))

    records = PlacementSweep(speed, ModelRegistry(project.models_dir), {"vulkan": engine}).run(
        sweep
    )

    assert len(records) == 5
    assert [r.metrics["tg_tokens_per_s"] is None for r in records] == [False] * 3 + [True] * 2
    assert all(r.notes.startswith("sweep gpu-igpu") for r in records)
    assert records[1].placement["label"] == "split[tensor_split=3/1]"


# --- Pareto --------------------------------------------------------------------------------
def test_pareto_front_keeps_only_non_dominated_points() -> None:
    points: list[dict[str, Any]] = [
        {"name": "q8", "speed": 30.0, "kld": 0.001},
        {"name": "q4", "speed": 45.0, "kld": 0.020},
        {"name": "q5", "speed": 38.0, "kld": 0.008},
        {"name": "bad", "speed": 35.0, "kld": 0.030},  # slower and worse than q4
        {"name": "missing", "speed": None, "kld": 0.0},
    ]

    front = pareto_front(points, maximize=("speed",), minimize=("kld",))

    assert [point["name"] for point in front] == ["q4", "q5", "q8"]


def test_vulkan_sweep_follows_the_device_numbers_measured_on_the_lab_laptop() -> None:
    """#7: Vulkan numbers the integrated GPU first, so Vulkan1 is the discrete GPU."""
    sweep_file = Path(__file__).parents[1] / "config" / "sweeps" / "vulkan-gpu-igpu-cpu.toml"
    placements = dict(load_sweep(sweep_file).expanded_placements())

    assert placements["dgpu"].devices == ("Vulkan1",)
    assert placements["igpu"].devices == ("Vulkan0",)
    assert placements["split[tensor_split=3/1]"].devices == ("Vulkan1", "Vulkan0")
    assert placements["ffn-on-cpu"].devices == ("Vulkan1",)
