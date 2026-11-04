"""Loading and validation of the TOML configuration files in ``config/``.

Each file becomes an immutable dataclass. Validation happens once, at load time, and every
error names the file and the field at fault, so a typo never surfaces later as an obscure
failure in the middle of a benchmark.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, TypeVar

from edge_smith.errors import ConfigError

#: Model and engine names become directory names: keep them simple and traversal-free.
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_HF_REPO = re.compile(r"^[A-Za-z0-9][\w.-]*/[\w.-]+$")
_MISSING: Any = object()
_E = TypeVar("_E", bound=Enum)


# ---------------------------------------------------------------------------
# Typed access to TOML tables
# ---------------------------------------------------------------------------
class TomlTable:
    """Typed, self-describing access to the fields of one TOML table.

    Args:
        data: The parsed table.
        where: Human-readable location used in error messages, e.g. ``models.toml, models[2]``.
    """

    def __init__(self, data: Mapping[str, Any], where: str) -> None:
        """Wrap ``data``; ``where`` prefixes every error message."""
        self._data = data
        self.where = where

    def _get(self, key: str, default: Any) -> Any:
        if key in self._data:
            return self._data[key]
        if default is _MISSING:
            raise ConfigError(f"{self.where}: field '{key}' is required")
        return default

    def _fail(self, key: str, expected: str) -> ConfigError:
        return ConfigError(f"{self.where}: field '{key}' must be {expected}")

    def string(self, key: str, default: Any = _MISSING) -> str:
        """Return a required (or defaulted) non-empty string."""
        value = self._get(key, default)
        if not isinstance(value, str) or not value:
            raise self._fail(key, "a non-empty string")
        return value

    def optional_string(self, key: str) -> str | None:
        """Return a string, or None when the field is absent."""
        return self.string(key) if key in self._data else None

    def boolean(self, key: str, default: Any = _MISSING) -> bool:
        """Return a boolean."""
        value = self._get(key, default)
        if not isinstance(value, bool):
            raise self._fail(key, "true or false")
        return value

    def number(self, key: str, default: Any = _MISSING) -> float:
        """Return an integer or float (booleans are refused)."""
        value = self._get(key, default)
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise self._fail(key, "a number")
        return float(value)

    def strings(self, key: str, default: Any = _MISSING) -> tuple[str, ...]:
        """Return a list of non-empty strings."""
        value = self._get(key, default)
        if not _is_list_of(value, str) or not all(value):
            raise self._fail(key, "a list of non-empty strings")
        return tuple(value)

    def integers(self, key: str, default: Any = _MISSING) -> tuple[int, ...]:
        """Return a list of integers."""
        value = self._get(key, default)
        if not _is_list_of(value, int) or any(isinstance(item, bool) for item in value):
            raise self._fail(key, "a list of integers")
        return tuple(value)

    def table(self, key: str, default: Any = _MISSING) -> TomlTable:
        """Return a nested table."""
        value = self._get(key, default)
        if not isinstance(value, Mapping):
            raise self._fail(key, "a table")
        return TomlTable(value, f"{self.where}, {key}")

    def tables(self, key: str, default: Any = _MISSING) -> list[TomlTable]:
        """Return an array of tables (``[[key]]`` in TOML)."""
        value = self._get(key, default)
        if not _is_list_of(value, Mapping):
            raise self._fail(key, "an array of tables")
        return [TomlTable(item, f"{self.where}, {key}[{i}]") for i, item in enumerate(value)]

    def names(self) -> list[str]:
        """Return the field names of the table."""
        return list(self._data)

    def as_dict(self) -> dict[str, Any]:
        """Return a shallow copy of the raw table."""
        return dict(self._data)

    def has(self, key: str) -> bool:
        """Return True when the field is present."""
        return key in self._data

    def choice(self, key: str, enum: type[_E], default: Any = _MISSING) -> _E:
        """Return the member of ``enum`` whose value is the field's string."""
        raw = self.string(key, default.value if isinstance(default, Enum) else default)
        try:
            return enum(raw)
        except ValueError:
            allowed = ", ".join(repr(member.value) for member in enum)
            raise self._fail(key, f"one of {allowed}") from None


def _is_list_of(value: object, kind: type | tuple[type, ...]) -> bool:
    return isinstance(value, list) and all(isinstance(item, kind) for item in value)


def read_toml(path: Path) -> TomlTable:
    """Parse a TOML file into a :class:`TomlTable` named after the file.

    Raises:
        ConfigError: When the file is missing or is not valid TOML.
    """
    try:
        with path.open("rb") as stream:
            return TomlTable(tomllib.load(stream), path.name)
    except FileNotFoundError:
        raise ConfigError(f"{path.name}: configuration file not found ({path})") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path.name}: invalid TOML ({error})") from None


def safe_name(table: TomlTable, key: str = "name") -> str:
    """Return a name that is safe to use as a directory name."""
    value = table.string(key)
    if not SAFE_NAME.match(value):
        raise ConfigError(
            f"{table.where}: '{value}' may only contain letters, digits, '.', '_' and '-'"
        )
    return value


# ---------------------------------------------------------------------------
# security.toml
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SecurityPolicy:
    """Rules that protect the machine from untrusted models and binaries."""

    trusted_hf_publishers: frozenset[str]
    allowed_model_extensions: frozenset[str]
    require_release_digest: bool = True
    watched_ports: tuple[int, ...] = ()


def load_security_policy(path: Path) -> SecurityPolicy:
    """Load ``security.toml``."""
    table = read_toml(path)
    extensions = frozenset(ext.lower() for ext in table.strings("allowed_model_extensions"))
    if any(not ext.startswith(".") for ext in extensions):
        raise ConfigError(f"{path.name}: extensions must start with a dot, e.g. '.gguf'")
    return SecurityPolicy(
        trusted_hf_publishers=frozenset(table.strings("trusted_hf_publishers")),
        allowed_model_extensions=extensions,
        require_release_digest=table.boolean("require_release_digest", True),
        watched_ports=table.integers("watched_ports", []),
    )


# ---------------------------------------------------------------------------
# privacy.toml
# ---------------------------------------------------------------------------
class HardwarePublication(Enum):
    """How much hardware detail may appear in published results."""

    CLASS = "class"  # component models, VRAM, RAM size and speed
    NONE = "none"  # only the random machine alias


@dataclass(frozen=True)
class PrivacyPolicy:
    """Rules that keep identifying information out of published results."""

    publish_hardware: HardwarePublication = HardwarePublication.CLASS
    redact_json_keys: frozenset[str] = frozenset()


def load_privacy_policy(path: Path) -> PrivacyPolicy:
    """Load ``privacy.toml``."""
    table = read_toml(path)
    return PrivacyPolicy(
        publish_hardware=table.choice(
            "publish_hardware", HardwarePublication, HardwarePublication.CLASS
        ),
        redact_json_keys=frozenset(key.lower() for key in table.strings("redact_json_keys", [])),
    )


# ---------------------------------------------------------------------------
# engines.toml
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class EngineSpec:
    """One llama.cpp backend build (cpu, cuda, vulkan, sycl, ...)."""

    name: str
    enabled: bool
    assets: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def asset_patterns(self, os_name: str) -> tuple[str, ...]:
        """Return the release-asset regular expressions for ``os_name`` (may be empty)."""
        return self.assets.get(os_name, ())


@dataclass(frozen=True)
class EngineCatalog:
    """The llama.cpp release to install and its backends."""

    repo: str
    tag: str
    engines: Mapping[str, EngineSpec]


SUPPORTED_SYSTEMS = ("windows", "linux", "macos")


def _load_engine(name: str, table: TomlTable) -> EngineSpec:
    if not SAFE_NAME.match(name):
        raise ConfigError(f"{table.where}: invalid engine name '{name}'")
    assets_table = table.table("assets", {})
    assets: dict[str, tuple[str, ...]] = {}
    for os_name in assets_table.names():
        if os_name not in SUPPORTED_SYSTEMS:
            raise ConfigError(f"{assets_table.where}: unknown system '{os_name}'")
        patterns = assets_table.strings(os_name)
        for pattern in patterns:
            _check_regex(pattern, assets_table.where)
        assets[os_name] = patterns
    return EngineSpec(name=name, enabled=table.boolean("enabled", True), assets=assets)


def _check_regex(pattern: str, where: str) -> None:
    try:
        re.compile(pattern)
    except re.error as error:
        raise ConfigError(f"{where}: invalid regular expression {pattern!r} ({error})") from None


def load_engine_catalog(path: Path) -> EngineCatalog:
    """Load ``engines.toml``."""
    table = read_toml(path)
    repo = table.string("repo")
    if not _HF_REPO.match(repo):  # same owner/name shape as GitHub
        raise ConfigError(f"{path.name}: 'repo' must look like owner/name")
    engines_table = table.table("engines")
    engines = {
        name: _load_engine(name, engines_table.table(name)) for name in engines_table.names()
    }
    return EngineCatalog(repo=repo, tag=table.string("tag", "latest"), engines=engines)


# ---------------------------------------------------------------------------
# models.toml
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ModelSpec:
    """A Hugging Face repository and the GGUF files to take from it."""

    name: str
    repo: str
    include: tuple[str, ...]
    enabled: bool = True
    revision: str | None = None
    role: str | None = None

    @property
    def publisher(self) -> str:
        """The Hugging Face organisation or user that publishes the repository."""
        return self.repo.split("/", 1)[0]


@dataclass(frozen=True)
class ModelCatalog:
    """All models known to the lab."""

    models: tuple[ModelSpec, ...]

    def get(self, name: str) -> ModelSpec:
        """Return the model called ``name``.

        Raises:
            ConfigError: When no model has that name.
        """
        for model in self.models:
            if model.name == name:
                return model
        known = ", ".join(model.name for model in self.models)
        raise ConfigError(f"models.toml: unknown model '{name}' (known: {known})")

    def enabled(self) -> tuple[ModelSpec, ...]:
        """Return the models whose ``enabled`` flag is true."""
        return tuple(model for model in self.models if model.enabled)


def _load_model(table: TomlTable) -> ModelSpec:
    name = safe_name(table)
    repo = table.string("repo")
    if not _HF_REPO.match(repo):
        raise ConfigError(f"{table.where}: 'repo' must look like owner/name, got '{repo}'")
    include = table.strings("include", ["*.gguf"])
    for pattern in include:
        if not pattern.lower().endswith(".gguf"):
            raise ConfigError(
                f"{table.where}: include pattern '{pattern}' must end with .gguf "
                "(only GGUF files are allowed into models/)"
            )
    return ModelSpec(
        name=name,
        repo=repo,
        include=include,
        enabled=table.boolean("enabled", True),
        revision=table.optional_string("revision"),
        role=table.optional_string("role"),
    )


def load_model_catalog(path: Path) -> ModelCatalog:
    """Load ``models.toml``."""
    models = tuple(_load_model(table) for table in read_toml(path).tables("models"))
    names = [model.name for model in models]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ConfigError(f"{path.name}: duplicated model names: {', '.join(duplicates)}")
    return ModelCatalog(models=models)


# ---------------------------------------------------------------------------
# results.toml
# ---------------------------------------------------------------------------
#: Where results are published by default: a sibling of the project, never an absolute path.
DEFAULT_ARCHIVE = "../edge-smith-results"


@dataclass(frozen=True)
class ResultsSettings:
    """Where ``edge-smith results publish`` copies the results.

    Attributes:
        archive: Archive directory, relative to the project root (or absolute).
    """

    archive: str = DEFAULT_ARCHIVE


def load_results_settings(path: Path) -> ResultsSettings:
    """Load ``results.toml``; a missing file means the default archive."""
    if not path.is_file():
        return ResultsSettings()
    return ResultsSettings(archive=read_toml(path).string("archive", DEFAULT_ARCHIVE))
