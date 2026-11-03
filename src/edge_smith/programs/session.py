"""Talking to a running program: one JSON line in, one JSON line out.

The program is started once, without a shell, and kept running for the whole batch, so
start-up (loading a model, a dictionary...) is paid once and measured apart. Two
background threads read its standard output and standard error, so a chatty program can
never block on a full pipe.
"""

from __future__ import annotations

import contextlib
import queue
import subprocess
import threading
from collections import deque
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import IO

from edge_smith.errors import ProgramError

#: Variables a program may inherit: what tools need to start, never tokens or keys.
_INHERITED = frozenset(
    {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
    }
)
_STDERR_LINES = 50
_ERROR_LINES = 3


def minimal_environment(
    parent: Mapping[str, str], extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Return the environment of a program: a short allow-list, UTF-8, and ``extra``.

    Secrets of the parent environment (``HF_TOKEN``, API keys...) are never passed on.
    """
    env = {key: value for key, value in parent.items() if key.upper() in _INHERITED}
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    env.update(extra or {})
    return env


def _pipe(stream: IO[str] | None) -> IO[str]:
    """Return a pipe opened by :class:`subprocess.Popen` (always set with ``PIPE``)."""
    if stream is None:
        raise ProgramError("program pipe is not open")
    return stream


def _pump(stream: IO[str], sink: queue.Queue[str | None]) -> None:
    for line in stream:
        sink.put(line)
    sink.put(None)


def _collect(stream: IO[str], lines: deque[str]) -> None:
    for line in stream:
        lines.append(line.rstrip("\r\n"))


class ProgramProcess:
    """A program started once and questioned line by line.

    Args:
        argv: Program and arguments.
        cwd: Working directory.
        env: Complete environment of the program.
        label: Name used in messages; defaults to the program's file name.
    """

    def __init__(
        self,
        argv: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        label: str | None = None,
    ) -> None:
        """Prepare the program; :meth:`start` launches it."""
        self._argv = [str(arg) for arg in argv]
        self._cwd = cwd
        self._env = dict(env)
        self._label = label or Path(self._argv[0]).name
        self._process: subprocess.Popen[str] | None = None
        self._answers: queue.Queue[str | None] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=_STDERR_LINES)
        self._threads: list[threading.Thread] = []

    def start(self) -> ProgramProcess:
        """Launch the program.

        Raises:
            ProgramError: When the program cannot be started.
        """
        try:
            self._process = subprocess.Popen(  # noqa: S603 - argument list, never a shell
                self._argv,
                cwd=self._cwd,
                env=self._env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as error:
            raise ProgramError(f"{self._label}: cannot start ({error})") from None
        stdout, stderr = _pipe(self._process.stdout), _pipe(self._process.stderr)
        self._threads = [
            threading.Thread(target=_pump, args=(stdout, self._answers)),
            threading.Thread(target=_collect, args=(stderr, self._stderr)),
        ]
        for thread in self._threads:
            thread.daemon = True
            thread.start()
        return self

    @property
    def pid(self) -> int:
        """Process identifier of the running program."""
        return self._running().pid

    def _running(self) -> subprocess.Popen[str]:
        if self._process is None:
            raise ProgramError(f"{self._label}: not started")
        return self._process

    def ask(self, line: str, timeout: float) -> str:
        """Send one input line and return the program's answer line.

        Raises:
            ProgramError: When the program exits, or does not answer in time.
        """
        stdin = _pipe(self._running().stdin)
        try:
            stdin.write(line + "\n")
            stdin.flush()
        except OSError:
            raise self._failure("stopped before reading its input") from None
        try:
            answer = self._answers.get(timeout=timeout)
        except queue.Empty:
            self._kill()
            raise ProgramError(f"{self._label} did not answer within {timeout:g} s") from None
        if answer is None:
            raise self._failure("exited before answering")
        return answer.rstrip("\r\n")

    def _failure(self, what: str) -> ProgramError:
        process = self._running()
        try:
            code: int | None = process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            code = None
        self._threads[-1].join(timeout=2)
        tail = " | ".join(list(self._stderr)[-_ERROR_LINES:]) or "no error message"
        return ProgramError(f"{self._label} {what} (exit code {code}): {tail}")

    def _kill(self) -> None:
        process = self._running()
        if process.poll() is None:
            process.kill()
            process.wait()

    def close(self) -> None:
        """Close the program's input, let it finish, and stop it if it does not."""
        if self._process is None:
            return
        if self._process.stdin is not None:
            with contextlib.suppress(OSError):  # the program already exited
                self._process.stdin.close()
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._kill()
        for thread in self._threads:
            thread.join(timeout=2)

    def __enter__(self) -> ProgramProcess:
        """Start the program."""
        return self.start()

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        """Stop the program."""
        self.close()
