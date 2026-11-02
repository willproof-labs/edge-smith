"""A ``llama-server`` that only this machine can reach.

Used to run quality evaluators (lm-evaluation-harness, EvalPlus...) against a model through
the OpenAI-compatible API. The server always binds to 127.0.0.1 and requires an API key
read from a file, so the key never appears in the process list or in shell history.
"""

from __future__ import annotations

import subprocess
import time
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from types import TracebackType
from typing import IO, Protocol

from edge_smith.engines.llama_cpp import LlamaCppEngine, Placement
from edge_smith.errors import EngineError

LOOPBACK = "127.0.0.1"


class ProcessHandle(Protocol):
    """The subset of :class:`subprocess.Popen` the server needs."""

    def poll(self) -> int | None:
        """Return the exit code, or None while running."""
        ...

    def terminate(self) -> None:
        """Ask the process to stop."""
        ...

    def wait(self, timeout: float | None = None) -> int:
        """Wait for the process to exit."""
        ...

    def kill(self) -> None:
        """Stop the process immediately."""
        ...


class Launcher(Protocol):
    """Starts long-running processes."""

    def start(self, args: Sequence[str], log_file: Path) -> ProcessHandle:
        """Start ``args`` with output redirected to ``log_file``."""
        ...


class PopenLauncher:
    """Start processes with :class:`subprocess.Popen`, without a shell."""

    def __init__(self) -> None:
        """Keep log streams open while their process runs."""
        self._logs: list[IO[bytes]] = []

    def start(self, args: Sequence[str], log_file: Path) -> ProcessHandle:
        """Start the process; stdout and stderr go to ``log_file``."""
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log = log_file.open("ab")
        self._logs.append(log)
        return subprocess.Popen(list(args), stdout=log, stderr=subprocess.STDOUT)  # noqa: S603


def http_health(url: str) -> bool:
    """Return True when ``url`` answers HTTP 200 (``/health`` needs no API key)."""
    if not url.startswith(f"http://{LOOPBACK}:"):
        raise EngineError(f"Health checks only target the loopback address, not {url}")
    try:
        with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - loopback only
            return bool(response.status == 200)
    except OSError:
        return False


class LlamaServer:
    """Context manager that runs ``llama-server`` for the duration of a ``with`` block.

    Args:
        engine: The llama.cpp build to use.
        model: GGUF model file.
        placement: Device placement.
        port: TCP port on 127.0.0.1.
        api_key_file: File holding the API key (created by ``edge-smith init``, owner-only).
        log_file: Where the server output goes.
        launcher: Starts the process.
        health: Returns True once the server is ready.
        sleep: Waits between health checks.
        extra_args: Additional llama-server options (context size, chat template...).
    """

    def __init__(
        self,
        engine: LlamaCppEngine,
        model: Path,
        placement: Placement,
        port: int,
        api_key_file: Path,
        log_file: Path,
        launcher: Launcher | None = None,
        health: Callable[[str], bool] = http_health,
        sleep: Callable[[float], None] = time.sleep,
        extra_args: Sequence[str] = (),
    ) -> None:
        """Prepare, but do not start, the server."""
        self._engine = engine
        self._model = model
        self._placement = placement
        self._port = port
        self._key_file = api_key_file
        self._log_file = log_file
        self._launcher = launcher or PopenLauncher()
        self._health = health
        self._sleep = sleep
        self._extra = list(extra_args)
        self._process: ProcessHandle | None = None
        self.ready_timeout = 300.0  # loading a model from a slow disk can take minutes

    @property
    def base_url(self) -> str:
        """Root URL of the server; the OpenAI API lives under ``/v1``."""
        return f"http://{LOOPBACK}:{self._port}"

    def args(self) -> list[str]:
        """Return the full command line."""
        return [
            str(self._engine.tool("llama-server")),
            "-m",
            str(self._model),
            "--host",
            LOOPBACK,
            "--port",
            str(self._port),
            "--api-key-file",
            str(self._key_file),
            "--no-webui",
            *self._placement.common_args(),
            *self._extra,
        ]

    def __enter__(self) -> LlamaServer:
        """Start the server and wait until it is ready."""
        self._process = self._launcher.start(self.args(), self._log_file)
        try:
            self._wait_until_ready(self._process)
        except BaseException:
            self._stop()
            raise
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop the server."""
        self._stop()

    def _wait_until_ready(self, process: ProcessHandle) -> None:
        deadline = time.monotonic() + self.ready_timeout
        while True:
            if process.poll() is not None:
                raise EngineError(f"llama-server exited during start-up; see {self._log_file}")
            if self._health(f"{self.base_url}/health"):
                return
            if time.monotonic() >= deadline:
                raise EngineError(
                    f"llama-server not ready after {self.ready_timeout:.0f} s; "
                    f"see {self._log_file}"
                )
            self._sleep(1.0)

    def _stop(self) -> None:
        if self._process is None or self._process.poll() is not None:
            return
        self._process.terminate()
        try:
            self._process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self._process.kill()
