"""Test doubles shared by several test modules."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from edge_smith.process import CommandResult

Responder = CommandResult | Callable[[Sequence[str]], CommandResult]


class FakeRunner:
    """A CommandRunner that records calls and answers from a table of canned results.

    Responses are looked up by the program's base name without extension (``nvidia-smi``,
    ``llama-bench``...), so tests do not depend on absolute paths or ``.exe`` suffixes.
    Unknown programs behave like a missing executable (exit code 127).
    """

    def __init__(self, responses: Mapping[str, Responder] | None = None) -> None:
        self.responses: dict[str, Responder] = dict(responses or {})
        self.calls: list[list[str]] = []

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult:
        self.calls.append(list(args))
        program = Path(args[0]).name.removesuffix(".exe")
        response = self.responses.get(program)
        if response is None:
            return CommandResult(tuple(args), 127, "", f"{program}: not found")
        if callable(response):
            return response(args)
        return CommandResult(tuple(args), response.returncode, response.stdout, response.stderr)

    def calls_to(self, program: str) -> list[list[str]]:
        return [call for call in self.calls if Path(call[0]).name.removesuffix(".exe") == program]


def ok(stdout: str = "", stderr: str = "") -> CommandResult:
    """A successful command result."""
    return CommandResult((), 0, stdout, stderr)


def failed(stderr: str = "error", code: int = 1) -> CommandResult:
    """A failed command result."""
    return CommandResult((), code, "", stderr)
