"""Declarative placement sweeps: GPU x iGPU x CPU experiments described in TOML.

A sweep file (``config/sweeps/*.toml``) lists engines, models and placements. Any placement
option given as a list of values is expanded into one run per value, so a single file can
describe, say, five tensor splits times three thread counts. Every combination is measured
with :class:`~edge_smith.benchmarks.speed.SpeedBenchmark` and failures (a split that does not
fit in VRAM) are recorded instead of stopping the sweep.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from edge_smith.benchmarks.speed import SpeedBenchmark
from edge_smith.config import TomlTable, read_toml, safe_name
from edge_smith.engines.llama_cpp import LlamaCppEngine, Placement
from edge_smith.errors import ConfigError, EngineError
from edge_smith.models.registry import ModelRegistry
from edge_smith.results.record import RunRecord

#: Placement options whose single value is already a list (e.g. ``devices = ["CUDA0"]``).
_LIST_OPTIONS = frozenset({"devices", "tensor_split", "override_tensor", "rpc"})
_PLACEMENT_OPTIONS = frozenset(Placement.__dataclass_fields__)


def _choices(key: str, value: Any) -> list[Any]:
    """Return the values to sweep for one option."""
    if key in _LIST_OPTIONS:
        is_many = isinstance(value, list) and bool(value) and isinstance(value[0], list)
        return value if is_many else [value]
    return value if isinstance(value, list) else [value]


def _describe(value: Any) -> str:
    if isinstance(value, list):
        return "/".join(f"{item:g}" if isinstance(item, float) else str(item) for item in value)
    return str(value)


@dataclass(frozen=True)
class PlacementTemplate:
    """One ``[[placements]]`` table, before expansion."""

    label: str
    options: Mapping[str, Any]

    def expand(self) -> Iterator[tuple[str, Placement]]:
        """Yield ``(label, placement)`` for every combination of swept values."""
        keys = list(self.options)
        choices = [_choices(key, self.options[key]) for key in keys]
        swept = [key for key, values in zip(keys, choices, strict=True) if len(values) > 1]
        for combination in itertools.product(*choices):
            values = dict(zip(keys, combination, strict=True))
            suffix = ",".join(f"{key}={_describe(values[key])}" for key in swept)
            yield (
                (f"{self.label}[{suffix}]" if suffix else self.label),
                Placement.from_dict(values),
            )


@dataclass(frozen=True)
class SweepDefinition:
    """A complete sweep, as loaded from a TOML file."""

    name: str
    description: str
    engines: tuple[str, ...]
    models: tuple[str, ...]
    placements: tuple[PlacementTemplate, ...]
    prompt: int = 512
    generate: int = 128
    reps: int = 3

    def expanded_placements(self) -> list[tuple[str, Placement]]:
        """Return every ``(label, placement)`` combination, in file order."""
        return [item for template in self.placements for item in template.expand()]


def _template(table: TomlTable) -> PlacementTemplate:
    label = safe_name(table, "label")
    options = {key: value for key, value in table.as_dict().items() if key != "label"}
    unknown = sorted(set(options) - _PLACEMENT_OPTIONS)
    if unknown:
        raise ConfigError(f"{table.where}: unknown placement option(s): {', '.join(unknown)}")
    template = PlacementTemplate(label, options)
    try:
        list(template.expand())  # validate every combination now, not mid-sweep
    except (TypeError, ValueError) as error:
        raise ConfigError(f"{table.where}: {error}") from None
    return template


def load_sweep(path: Path) -> SweepDefinition:
    """Load and validate a sweep file.

    Raises:
        ConfigError: When the file is malformed or a placement is invalid.
    """
    table = read_toml(path)
    bench = table.table("bench", {})
    return SweepDefinition(
        name=safe_name(table),
        description=table.string("description", "-"),
        engines=table.strings("engines"),
        models=table.strings("models"),
        placements=tuple(_template(item) for item in table.tables("placements")),
        prompt=int(bench.number("prompt", 512)),
        generate=int(bench.number("generate", 128)),
        reps=int(bench.number("reps", 3)),
    )


class PlacementSweep:
    """Run a sweep definition.

    Args:
        speed: The speed benchmark that measures and publishes each run.
        registry: Resolves model references.
        engines: Installed engines by name.
    """

    def __init__(
        self,
        speed: SpeedBenchmark,
        registry: ModelRegistry,
        engines: Mapping[str, LlamaCppEngine],
    ) -> None:
        """Store the collaborators."""
        self._speed = speed
        self._registry = registry
        self._engines = engines

    def run(self, sweep: SweepDefinition) -> list[RunRecord]:
        """Measure every engine x model x placement combination."""
        missing = [name for name in sweep.engines if name not in self._engines]
        if missing:
            raise EngineError(f"Engine(s) not installed: {', '.join(missing)}")
        models = {reference: self._registry.resolve(reference) for reference in sweep.models}
        records = []
        for engine_name, (reference, path), (label, placement) in itertools.product(
            sweep.engines, models.items(), sweep.expanded_placements()
        ):
            records.append(
                self._speed.run(
                    self._engines[engine_name],
                    reference,
                    path,
                    placement,
                    prompt=sweep.prompt,
                    generate=sweep.generate,
                    reps=sweep.reps,
                    label=label,
                    notes=f"sweep {sweep.name}",
                )
            )
        return records
