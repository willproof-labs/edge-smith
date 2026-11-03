"""Running external programs (llama.cpp tools, nvidia-smi, netsh...).

Every external call goes through a :class:`CommandRunner`. Production code uses
:class:`SubprocessRunner`; tests inject a fake that returns canned output, so no test needs
a GPU or a particular operating system. Arguments are always passed as a list and never
through a shell, so file names can never be interpreted as commands.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from edge_smith.errors import CommandError

#: Exit code used, as by POSIX shells, when the program does not exist.
NOT_FOUND = 127

#: Windows reports crashes as NTSTATUS codes; explain the frequent ones.
WINDOWS_CRASHES = {
    0xC0000005: "access violation: the program crashed; with a GPU backend, update the GPU driver",
    0xC0000135: "a DLL is missing: reinstall the engine or its runtime",
    0xC000001D: "illegal instruction: this build needs a newer processor",
    0xC0000409: "stack buffer overrun: the program aborted",
}


def explain_exit_code(code: int) -> str:
    """Return ``code``, followed by an explanation when it is a known Windows crash."""
    status = code & 0xFFFFFFFF
    reason = WINDOWS_CRASHES.get(status)
    return f"{code} (0x{status:08X}, {reason})" if reason else str(code)


@dataclass(frozen=True)
class CommandResult:
    """The outcome of one external command."""

    args: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        """True when the command exited with code 0."""
        return self.returncode == 0

    @property
    def program(self) -> str:
        """The base name of the program, for messages."""
        return Path(self.args[0]).name if self.args else "?"

    def check(self) -> CommandResult:
        """Return ``self``, or raise when the command failed.

        Raises:
            CommandError: With the program name, exit code and the end of stderr.
        """
        if not self.ok:
            tail = "\n".join(self.stderr.strip().splitlines()[-5:])
            code = explain_exit_code(self.returncode)
            raise CommandError(f"{self.program} failed with exit code {code}: {tail}".rstrip())
        return self


class CommandRunner(Protocol):
    """Anything that can run a program and capture its output."""

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult:
        """Run ``args`` (program first) and return its result; never raise on failure."""
        ...


class SubprocessRunner:
    """Run programs with :func:`subprocess.run`, without a shell."""

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult:
        """Run a program; missing programs and timeouts become failed results."""
        argv = tuple(str(arg) for arg in args)
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                cwd=cwd,
                env=dict(env) if env is not None else None,
                check=False,
            )
        except FileNotFoundError:
            return CommandResult(argv, NOT_FOUND, "", f"{argv[0]}: program not found")
        except subprocess.TimeoutExpired:
            return CommandResult(argv, -1, "", f"{argv[0]}: timed out after {timeout} s")
        return CommandResult(argv, completed.returncode, completed.stdout, completed.stderr)
