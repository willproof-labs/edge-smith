"""Tests for edge_smith.engines.server: a llama-server reachable from this machine only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from edge_smith.engines.llama_cpp import LlamaCppEngine, Placement
from edge_smith.engines.server import LlamaServer
from edge_smith.errors import EngineError
from tests.conftest import write_file
from tests.fakes import FakeRunner


class FakeProcess:
    def __init__(self, exit_code: int | None = None) -> None:
        self.exit_code = exit_code
        self.terminated = False

    def poll(self) -> int | None:
        return self.exit_code

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        self.terminated = True


class FakeLauncher:
    def __init__(self, process: FakeProcess) -> None:
        self.process = process
        self.args: list[str] = []

    def start(self, args: Sequence[str], log_file: Path) -> FakeProcess:
        self.args = list(args)
        return self.process


def make_server(
    tmp_path: Path, process: FakeProcess, healthy_after: int = 2
) -> tuple[LlamaServer, FakeLauncher]:
    directory = tmp_path / "engines" / "cuda"
    write_file(directory / "llama-server", b"")
    engine = LlamaCppEngine("cuda", directory, FakeRunner())
    launcher = FakeLauncher(process)
    probes = iter([False] * healthy_after + [True] * 100)
    server = LlamaServer(
        engine=engine,
        model=tmp_path / "m.gguf",
        placement=Placement(devices=("CUDA0",)),
        port=8012,
        api_key_file=tmp_path / "private" / "api.key",
        log_file=tmp_path / "server.log",
        launcher=launcher,
        health=lambda url: next(probes),
        sleep=lambda seconds: None,
    )
    return server, launcher


def test_server_binds_to_loopback_with_an_api_key(tmp_path: Path) -> None:
    server, launcher = make_server(tmp_path, FakeProcess())

    with server as running:
        assert running.base_url == "http://127.0.0.1:8012"

    args = launcher.args
    assert args[args.index("--host") + 1] == "127.0.0.1"
    assert args[args.index("--port") + 1] == "8012"
    assert args[args.index("--api-key-file") + 1] == str(tmp_path / "private" / "api.key")
    assert "-dev" in args
    assert launcher.process.terminated


def test_a_server_that_exits_during_start_up_is_reported(tmp_path: Path) -> None:
    server, _ = make_server(tmp_path, FakeProcess(exit_code=1), healthy_after=1000)

    with pytest.raises(EngineError, match="exited"), server:
        pass


def test_a_server_that_never_becomes_healthy_times_out(tmp_path: Path) -> None:
    server, launcher = make_server(tmp_path, FakeProcess(), healthy_after=1000)
    server.ready_timeout = 0

    with pytest.raises(EngineError, match="not ready"), server:
        pass
    assert launcher.process.terminated
