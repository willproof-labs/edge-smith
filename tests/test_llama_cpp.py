"""Tests for edge_smith.engines.llama_cpp: command lines and output parsing of llama.cpp tools."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from edge_smith.engines.llama_cpp import (
    Device,
    EngineVersion,
    LlamaCppEngine,
    Placement,
    parse_bench_jsonl,
    parse_devices,
    parse_perplexity,
    parse_version,
)
from edge_smith.errors import EngineError
from edge_smith.process import CommandResult
from tests.conftest import write_file
from tests.fakes import FakeRunner, ok

DEVICES_OUTPUT = """\
ggml_cuda_init: found 1 CUDA devices:
  Device 0: NVIDIA GeForce RTX 4060 Laptop GPU, compute capability 8.6, VMM: yes
Available devices:
  CUDA0: NVIDIA GeForce RTX 4060 Laptop GPU (4096 MiB, 3434 MiB free)
  Vulkan0: Intel(R) Arc(TM) Graphics (8079 MiB, 7255 MiB free)
"""

PERPLEXITY_OUTPUT = """\
[1]15.4093,[2]16.5016,[3]14.8888,
Final estimate: PPL = 14.9122 +/- 0.10751
"""

KLD_OUTPUT = """\
====== Perplexity statistics ======
Mean PPL(Q)                   :  15.105831 ±   0.109466
Mean PPL(base)                :  14.912209 ±   0.107514
====== KL divergence statistics ======
Mean    KLD:   0.021834 ±   0.000201
Maximum KLD:   4.523110
====== Token probability statistics ======
Same top p: 94.512 ±  0.061 %
"""


def bench_line(**fields: object) -> str:
    base: dict[str, object] = {
        "build_number": 6990,
        "model_filename": "/home/alice/edge-smith/models/m/m-Q4_K_M.gguf",
        "n_prompt": 512,
        "n_gen": 0,
        "avg_ts": 812.5,
        "stddev_ts": 3.1,
        "devices": "CUDA0",
        "n_gpu_layers": 99,
    }
    base.update(fields)
    return json.dumps(base)


def make_engine(tmp_path: Path, runner: FakeRunner, suffix: str = "") -> LlamaCppEngine:
    directory = tmp_path / "engines" / "cuda"
    for tool in ("llama-bench", "llama-perplexity", "llama-server", "llama-cli"):
        write_file(directory / "build" / "bin" / f"{tool}{suffix}", b"")
    return LlamaCppEngine("cuda", directory, runner)


# --- parsing -------------------------------------------------------------------------------
def test_parse_devices_reads_the_available_devices_section() -> None:
    assert parse_devices(DEVICES_OUTPUT) == [
        Device("CUDA0", "NVIDIA GeForce RTX 4060 Laptop GPU", 4096, 3434),
        Device("Vulkan0", "Intel(R) Arc(TM) Graphics", 8079, 7255),
    ]
    assert parse_devices(DEVICES_OUTPUT)[1].backend == "Vulkan"


def test_parse_version_returns_the_build_tag() -> None:
    assert parse_version("version: 6990 (a1b2c3d)\nbuilt with MSVC") == "b6990"
    assert parse_version("garbage") == "unknown"


def test_a_build_without_its_number_has_an_unknown_version() -> None:
    # Release binaries built without the git history report build 0 (#38).
    assert parse_version("version: 0 (unknown)\nbuilt with MSVC") == "unknown"
    assert parse_bench_jsonl(bench_line(build_number=0))[0].build == "unknown"


def test_parse_bench_jsonl_separates_prompt_and_generation_tests() -> None:
    output = "\n".join([bench_line(), bench_line(n_prompt=0, n_gen=128, avg_ts=41.2)])

    rows = parse_bench_jsonl(output)

    assert [(row.test, row.tokens_per_second) for row in rows] == [
        ("pp512", 812.5),
        ("tg128", 41.2),
    ]
    assert rows[0].model_file == "m-Q4_K_M.gguf"  # no directory: it would reveal the user


def test_parse_perplexity_final_estimate() -> None:
    result = parse_perplexity(PERPLEXITY_OUTPUT)

    assert result.ppl == pytest.approx(14.9122)
    assert result.ppl_error == pytest.approx(0.10751)
    assert result.kld is None


def test_parse_perplexity_with_kl_divergence() -> None:
    result = parse_perplexity(KLD_OUTPUT)

    assert result.ppl == pytest.approx(15.105831)
    assert result.ppl_base == pytest.approx(14.912209)
    assert result.kld == pytest.approx(0.021834)
    assert result.kld_max == pytest.approx(4.52311)
    assert result.same_top_p == pytest.approx(94.512)


def test_unparseable_perplexity_output_is_an_engine_error() -> None:
    with pytest.raises(EngineError, match="perplexity"):
        parse_perplexity("crashed")


# --- placement ------------------------------------------------------------------------------
def test_placement_renders_llama_bench_and_common_syntaxes() -> None:
    placement = Placement(
        devices=("CUDA0", "Vulkan0"),
        n_gpu_layers=99,
        split_mode="layer",
        tensor_split=(3, 1),
        override_tensor=(r"blk\.[0-9]\.ffn_.*=CPU", "token_embd=CPU"),
        threads=8,
        flash_attn=True,
    )

    bench = placement.bench_args()
    common = placement.common_args()

    assert bench[bench.index("-dev") + 1] == "CUDA0/Vulkan0"
    assert bench[bench.index("-ts") + 1] == "3/1"
    assert bench[bench.index("-ot") + 1] == r"blk\.[0-9]\.ffn_.*=CPU;token_embd=CPU"
    assert common[common.index("-dev") + 1] == "CUDA0,Vulkan0"
    assert common[common.index("-ts") + 1] == "3,1"
    assert common[common.index("-ot") + 1] == r"blk\.[0-9]\.ffn_.*=CPU,token_embd=CPU"
    assert bench[bench.index("-fa") + 1] == "1"
    assert common[common.index("-fa") + 1] == "on"
    assert common[common.index("-t") + 1] == "8"


def test_cpu_only_placement_disables_gpu_layers() -> None:
    assert Placement.cpu_only(threads=4).bench_args() == ["-dev", "none", "-ngl", "0", "-t", "4"]


def test_placement_round_trips_through_a_dictionary() -> None:
    placement = Placement(devices=("CUDA0",), tensor_split=(1.5, 1), n_cpu_moe=4)

    assert Placement.from_dict(placement.to_dict()) == placement


# --- engine --------------------------------------------------------------------------------
def test_engine_finds_tools_in_nested_build_directories(tmp_path: Path) -> None:
    engine = make_engine(tmp_path, FakeRunner())

    assert engine.tool("llama-bench").name == "llama-bench"


def test_missing_tool_is_an_engine_error(tmp_path: Path) -> None:
    engine = LlamaCppEngine("vulkan", tmp_path / "engines" / "vulkan", FakeRunner())

    with pytest.raises(EngineError, match="edge-smith engines install"):
        engine.tool("llama-bench")


def test_engine_lists_devices_and_version(tmp_path: Path) -> None:
    def cli(args: Sequence[str]) -> CommandResult:
        if "--list-devices" in args:
            return ok(DEVICES_OUTPUT)
        return ok(stderr="version: 6990 (a1b2c3d)\n")

    runner = FakeRunner({"llama-cli": cli})
    engine = make_engine(tmp_path, runner)

    assert [device.name for device in engine.list_devices()] == ["CUDA0", "Vulkan0"]
    assert engine.version() == "b6990"
    assert runner.calls_to("llama-cli")[0][1:] == ["--list-devices"]


def test_version_is_unknown_rather_than_an_error_when_llama_cli_is_missing(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "engines" / "cuda"
    write_file(directory / "llama-bench", b"")

    assert LlamaCppEngine("cuda", directory, FakeRunner()).version_or_unknown() == "unknown"


def test_the_installed_release_names_a_build_that_cannot_name_itself(tmp_path: Path) -> None:
    directory = tmp_path / "engines" / "cuda"
    write_file(directory / "llama-cli", b"")
    silent = FakeRunner({"llama-cli": ok(stderr="version: 0 (unknown)\n")})
    speaking = FakeRunner({"llama-cli": ok(stderr="version: 6990 (a1b2c3d)\n")})

    assert LlamaCppEngine("cuda", directory, silent, release="b11960").version_or_unknown() == (
        "b11960"
    )
    assert LlamaCppEngine("cuda", directory, silent).version_or_unknown() == "unknown"
    assert LlamaCppEngine("cuda", directory, speaking, release="b11960").version() == "b6990"


def test_an_engine_says_where_its_version_comes_from(tmp_path: Path) -> None:
    # A reader of the archive must know how far to trust the version (#40).
    directory = tmp_path / "engines" / "cuda"
    write_file(directory / "llama-cli", b"")
    silent = FakeRunner({"llama-cli": ok(stderr="version: 0 (unknown)\n")})
    speaking = FakeRunner({"llama-cli": ok(stderr="version: 6990 (a1b2c3d)\n")})

    assert LlamaCppEngine("cuda", directory, speaking, release="b11960").identify() == (
        EngineVersion("b6990", "build")
    )
    assert LlamaCppEngine("cuda", directory, silent, release="b11960").identify() == (
        EngineVersion("b11960", "install-manifest")
    )
    assert LlamaCppEngine("cuda", directory, silent).identify() == (
        EngineVersion("unknown", "unknown")
    )


def test_engine_bench_builds_the_command_and_parses_rows(tmp_path: Path) -> None:
    runner = FakeRunner({"llama-bench": ok(bench_line())})
    engine = make_engine(tmp_path, runner)
    model = tmp_path / "m.gguf"

    rows = engine.bench(model, Placement(devices=("CUDA0",)), prompt=512, generate=128, reps=3)

    call = runner.calls_to("llama-bench")[0]
    assert call[call.index("-m") + 1] == str(model)
    assert call[call.index("-o") + 1] == "jsonl"
    assert call[call.index("-p") + 1] == "512"
    assert call[call.index("-n") + 1] == "128"
    assert call[call.index("-r") + 1] == "3"
    assert rows[0].tokens_per_second == 812.5
