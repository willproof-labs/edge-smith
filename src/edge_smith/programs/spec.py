"""Declaration of local programs (``config/programs.toml``).

Example::

    [[programs]]
    name = "word-stats"
    kind = "python"                     # or "executable"
    target = "word_stats:analyse"       # python: module:function
    path = "examples/programs"          # python: directory searched first
    fingerprint = ["examples/programs/word_stats.py"]

    [[programs]]
    name = "word-stats-cli"
    kind = "executable"
    command = ["{python}", "examples/programs/word_stats.py"]

Paths are relative to the project root. ``{python}`` stands for the interpreter that runs
edge-smith, so examples work on every machine.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from edge_smith.config import SAFE_NAME, TomlTable, read_toml
from edge_smith.errors import ConfigError
from edge_smith.programs import host

#: Placeholder for the interpreter that runs edge-smith.
PYTHON_PLACEHOLDER = "{python}"


class ProgramKind(Enum):
    """How a program is started."""

    EXECUTABLE = "executable"
    PYTHON = "python"


@dataclass(frozen=True)
class ProgramSpec:
    """One local program.

    Attributes:
        name: Short name, used in results and on the command line.
        kind: An executable, or a Python function served by the host.
        command: Executable and its arguments (executables only).
        target: ``module:function`` (Python functions only).
        path: Directory searched first for the module (Python functions only).
        python: Interpreter for a Python function; defaults to edge-smith's own.
        fingerprint: Files whose SHA-256 is checked before every run.
        env: Extra environment variables given to the program.
        description: Free text.
        startup_timeout_s: Seconds allowed for the first answer, start-up included.
        timeout_s: Seconds allowed for each following answer.
    """

    name: str
    kind: ProgramKind
    command: tuple[str, ...] = ()
    target: str | None = None
    path: str | None = None
    python: str = PYTHON_PLACEHOLDER
    fingerprint: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict)
    description: str = ""
    startup_timeout_s: float = 120.0
    timeout_s: float = 60.0

    def argv(self, root: Path, python: str) -> list[str]:
        """Return the command line that starts the program.

        Args:
            root: The project root; relative program paths are resolved against it.
            python: The interpreter that ``{python}`` stands for.
        """
        if self.kind is ProgramKind.PYTHON:
            interpreter = python if self.python == PYTHON_PLACEHOLDER else self.python
            argv = [interpreter, str(host.__file__), str(self.target)]
            return [*argv, "--path", str(root / self.path)] if self.path else argv
        argv = [python if arg == PYTHON_PLACEHOLDER else arg for arg in self.command]
        program = argv[0]
        if ("/" in program or "\\" in program) and not Path(program).is_absolute():
            argv[0] = str(root / program)
        return argv

    def fingerprint_files(self, root: Path, python: str) -> list[Path]:
        """Return the files to fingerprint: the declared ones, or the executable itself."""
        if self.fingerprint:
            return [root / name for name in self.fingerprint]
        if self.kind is ProgramKind.PYTHON:
            return []
        program = self.argv(root, python)[0]
        found = Path(program) if Path(program).is_file() else None
        located = shutil.which(program)
        if found is None and located:
            found = Path(located)
        return [found] if found else []


@dataclass(frozen=True)
class ProgramCatalog:
    """Every declared program, in file order."""

    programs: tuple[ProgramSpec, ...] = ()

    def get(self, name: str) -> ProgramSpec:
        """Return a program by name.

        Raises:
            ConfigError: When no program has that name.
        """
        for spec in self.programs:
            if spec.name == name:
                return spec
        known = ", ".join(spec.name for spec in self.programs) or "none"
        raise ConfigError(f"programs.toml: unknown program {name!r} (known programs: {known})")


def _timeout(table: TomlTable, key: str, default: float) -> float:
    value = table.number(key, default)
    if value <= 0:
        raise ConfigError(f"{table.where}: field '{key}' must be greater than 0")
    return value


def _environment(table: TomlTable) -> dict[str, str]:
    if not table.has("env"):
        return {}
    env = table.table("env")
    return {key: env.string(key) for key in env.names()}


def _load_program(table: TomlTable) -> ProgramSpec:
    name = table.string("name")
    if not SAFE_NAME.match(name):
        raise ConfigError(
            f"{table.where}: field 'name' may only contain letters, digits, '.', '_' and '-'"
        )
    kind = table.choice("kind", ProgramKind)
    command: tuple[str, ...] = ()
    target = path = None
    if kind is ProgramKind.EXECUTABLE:
        command = table.strings("command")
        if not command:
            raise ConfigError(f"{table.where}: field 'command' must name the executable")
    else:
        target = table.string("target")
        module, _, function = target.partition(":")
        if not module or not function:
            raise ConfigError(f"{table.where}: field 'target' must be module:function")
        path = table.optional_string("path")
    return ProgramSpec(
        name=name,
        kind=kind,
        command=command,
        target=target,
        path=path,
        python=table.string("python", PYTHON_PLACEHOLDER),
        fingerprint=table.strings("fingerprint", []),
        env=_environment(table),
        description=table.string("description", "") if table.has("description") else "",
        startup_timeout_s=_timeout(table, "startup_timeout_s", 120.0),
        timeout_s=_timeout(table, "timeout_s", 60.0),
    )


def load_program_catalog(path: Path) -> ProgramCatalog:
    """Load ``programs.toml``; a missing file means no program.

    Raises:
        ConfigError: When a program is invalid or two programs share a name.
    """
    if not path.is_file():
        return ProgramCatalog()
    programs = [_load_program(table) for table in read_toml(path).tables("programs", [])]
    seen: set[str] = set()
    for spec in programs:
        if spec.name in seen:
            raise ConfigError(f"{path.name}: program {spec.name!r} is declared twice")
        seen.add(spec.name)
    return ProgramCatalog(tuple(programs))
