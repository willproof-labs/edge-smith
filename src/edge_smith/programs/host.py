"""Serve one Python function over the line protocol of edge-smith's local programs.

edge-smith runs this file by its path, with the interpreter chosen for the program::

    python host.py module:function --path DIRECTORY

It reads one JSON value per line on its standard input, calls the function with it and
writes the JSON result on its own line. Anything the function prints goes to the standard
error, so it can never corrupt the protocol. The first exception stops the host with exit
code 1 and its traceback on the standard error.

This file uses the standard library only, so it works with any interpreter: the program's
own virtual environment does not need edge-smith installed.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import sys
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO

Function = Callable[[Any], Any]


def _forget_own_directory() -> None:
    """Remove this file's directory from the import path.

    Python puts the directory of the script it runs first on ``sys.path``; the sibling
    modules of this file would otherwise shadow the program's own modules.
    """
    here = Path(__file__).resolve().parent
    sys.path[:] = [entry for entry in sys.path if entry and Path(entry).resolve() != here]


def load(target: str, path: str | None = None) -> Function:
    """Import ``module:function``, looking in ``path`` first when it is given."""
    module_name, _, function_name = target.partition(":")
    if path:
        sys.path.insert(0, path)
    module = importlib.import_module(module_name)
    function = getattr(module, function_name)
    if not callable(function):
        raise TypeError(f"{target} is not callable")
    return function  # type: ignore[no-any-return]


def serve(function: Function, stdin: TextIO, stdout: TextIO) -> None:
    """Answer every non-empty input line with the function's JSON result."""
    for line in stdin:
        if not line.strip():
            continue
        value = json.loads(line)
        with contextlib.redirect_stdout(sys.stderr):
            result = function(value)
        stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        stdout.flush()


def main(
    argv: Sequence[str] | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Serve the function named on the command line; return the exit code."""
    parser = argparse.ArgumentParser(description="Serve a Python function, one JSON per line.")
    parser.add_argument("target", help="module:function")
    parser.add_argument("--path", help="directory searched first for the module")
    args = parser.parse_args(argv)
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        serve(load(args.target, args.path), stdin, stdout)
    except Exception:  # every failure ends the run: report it, never hide it
        traceback.print_exc(file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    _forget_own_directory()
    sys.exit(main())
