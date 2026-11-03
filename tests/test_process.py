"""Tests for edge_smith.process: running external tools without a shell."""

from __future__ import annotations

import sys

import pytest

from edge_smith.errors import CommandError
from edge_smith.process import CommandResult, SubprocessRunner


def test_subprocess_runner_captures_output_and_exit_code() -> None:
    result = SubprocessRunner().run(
        [sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr)"]
    )

    assert result.returncode == 0
    assert result.stdout.strip() == "out"
    assert result.stderr.strip() == "err"


def test_missing_program_is_reported_as_exit_code_127() -> None:
    result = SubprocessRunner().run(["edge-smith-program-that-does-not-exist"])

    assert result.returncode == 127
    assert not result.ok


def test_timeout_is_reported_as_a_failure() -> None:
    result = SubprocessRunner().run(
        [sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2
    )

    assert not result.ok
    assert "timed out" in result.stderr


def test_check_raises_with_the_program_name_and_stderr() -> None:
    result = CommandResult(("/opt/llama-bench", "-m", "x"), 2, "", "bad model")

    with pytest.raises(CommandError, match=r"llama-bench.*bad model"):
        result.check()


@pytest.mark.parametrize("code", [3221225477, -1073741819])
def test_windows_crash_codes_are_explained(code: int) -> None:
    result = CommandResult(("C:/lab/llama-cli.exe", "--list-devices"), code, "", "")

    with pytest.raises(CommandError, match=r"0xC0000005.*access violation.*driver"):
        result.check()


def test_a_missing_dll_is_explained() -> None:
    result = CommandResult(("llama-cli.exe",), 3221225781, "", "")

    with pytest.raises(CommandError, match=r"0xC0000135.*DLL"):
        result.check()
