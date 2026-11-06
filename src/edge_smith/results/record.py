"""The unit of every published result: one measurement of one configuration."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def public_day(today: date | None = None) -> str:
    """Return the date as published: the day only, never the time."""
    return (today or date.today()).isoformat()


@dataclass(frozen=True)
class RunRecord:
    """One benchmark measurement, ready to be published.

    Attributes:
        kind: Family of the measurement: ``speed``, ``fidelity``, ``placement``...
        machine: The machine alias, never its real name.
        day: ISO day of the measurement (``YYYY-MM-DD``); times are not published.
        model: Model reference, e.g. ``gemma4-e2b:Q4_K_M``.
        engine: llama.cpp backend, e.g. ``cuda`` or ``vulkan``.
        engine_version: llama.cpp build, e.g. ``b6990``.
        engine_version_source: Where ``engine_version`` comes from: ``build``,
            ``install-manifest``, ``fingerprint`` or ``unknown``; None in records made
            before the field existed.
        placement: How the model was spread over devices (devices, splits, threads...).
        metrics: Measured values; None when a value could not be measured.
        hardware: Public hardware summary, or None when the privacy policy forbids it.
        notes: Free text.
    """

    kind: str
    machine: str
    day: str
    model: str
    engine: str
    engine_version: str
    placement: Mapping[str, Any] = field(default_factory=dict)
    metrics: Mapping[str, float | None] = field(default_factory=dict)
    hardware: Mapping[str, Any] | None = None
    notes: str = ""
    engine_version_source: str | None = None

    def __post_init__(self) -> None:
        """Refuse anything more precise than a day."""
        if not _ISO_DAY.match(self.day):
            raise ValueError(f"'day' must be YYYY-MM-DD, got {self.day!r}")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RunRecord:
        """Build a record from :meth:`to_dict` output, ignoring unknown keys."""
        known = cls.__dataclass_fields__
        return cls(**{key: value for key, value in data.items() if key in known})
