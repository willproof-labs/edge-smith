"""Resolution of short model references such as ``gemma4-e2b:Q4_K_M`` to GGUF files.

Models live in ``models/<name>/``. A reference names the directory and, optionally, the
quantization; vision projectors (``mmproj``), multi-token prediction draft heads (``mtp-``)
and the second and later parts of split models are never returned: they are not models of
their own, and llama.cpp loads split parts from the first one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from edge_smith.config import SAFE_NAME
from edge_smith.errors import AmbiguousModelError, ConfigError, ModelNotFoundError

_SPLIT_PART = re.compile(r"-(\d{5})-of-\d{5}$")
_QUANT_SUFFIX = re.compile(r"[-_.]((?:UD-)?I?Q\d+(?:_[A-Z0-9]+)*|BF16|F16|F32)$", re.IGNORECASE)


@dataclass(frozen=True)
class ModelReference:
    """A model name plus an optional quantization label."""

    name: str
    quantization: str | None = None

    @classmethod
    def parse(cls, text: str) -> ModelReference:
        """Parse ``name`` or ``name:QUANT``.

        Raises:
            ConfigError: When the name contains unsafe characters.
        """
        name, _, quantization = text.partition(":")
        if not SAFE_NAME.match(name):
            raise ConfigError(f"Invalid model name '{name}'")
        return cls(name, quantization or None)

    def __str__(self) -> str:
        """Return the reference in ``name:QUANT`` form."""
        return f"{self.name}:{self.quantization}" if self.quantization else self.name


def quantization_of(path: Path) -> str | None:
    """Return the quantization label in a GGUF file name, e.g. ``Q4_K_M``, if any."""
    stem = _SPLIT_PART.sub("", path.stem)
    match = _QUANT_SUFFIX.search(stem)
    return match.group(1) if match else None


def is_loadable_model(path: Path) -> bool:
    """Return False for projectors, draft heads and split parts other than the first."""
    name = path.name.lower()
    if path.suffix.lower() != ".gguf" or "mmproj" in name or name.startswith("mtp-"):
        return False
    split = _SPLIT_PART.search(path.stem)
    return split is None or int(split.group(1)) == 1


def _matches_quantization(path: Path, quantization: str) -> bool:
    stem = _SPLIT_PART.sub("", path.stem).upper()
    token = re.escape(quantization.upper())
    return re.search(rf"(?:^|[-_.]){token}$", stem) is not None


class ModelRegistry:
    """Find downloaded model files by reference.

    Args:
        models_dir: The ``models/`` directory of the project.
    """

    def __init__(self, models_dir: Path) -> None:
        """Create a registry over ``models_dir``."""
        self._models_dir = models_dir

    def files(self, name: str) -> list[Path]:
        """Return the loadable GGUF files of one model, sorted by name."""
        directory = self._models_dir / name
        if not directory.is_dir():
            return []
        return sorted(p for p in directory.rglob("*.gguf") if is_loadable_model(p))

    def available(self) -> list[ModelReference]:
        """Return a reference for every loadable file of every downloaded model."""
        if not self._models_dir.is_dir():
            return []
        references = []
        for directory in sorted(p for p in self._models_dir.iterdir() if p.is_dir()):
            for path in self.files(directory.name):
                references.append(ModelReference(directory.name, quantization_of(path)))
        return references

    def resolve(self, reference: str) -> Path:
        """Return the model file designated by ``reference``.

        ``reference`` is either an existing file path or ``name[:QUANT]``.

        Raises:
            ModelNotFoundError: When nothing matches.
            AmbiguousModelError: When several files match and no quantization was given.
        """
        as_path = Path(reference).expanduser()
        if as_path.is_file():
            return as_path
        ref = ModelReference.parse(reference)
        candidates = self.files(ref.name)
        if ref.quantization:
            candidates = [p for p in candidates if _matches_quantization(p, ref.quantization)]
        if len(candidates) == 1:
            return candidates[0]
        if not candidates:
            raise ModelNotFoundError(self._not_found_message(ref))
        options = ", ".join(f"{ref.name}:{quantization_of(p) or p.name}" for p in candidates)
        raise AmbiguousModelError(f"'{ref}' matches several files; choose one of: {options}")

    def _not_found_message(self, ref: ModelReference) -> str:
        present = self.files(ref.name)
        if not present:
            return (
                f"Model '{ref.name}' is not downloaded. Run: edge-smith models download {ref.name}"
            )
        labels = ", ".join(sorted({quantization_of(p) or p.name for p in present}))
        return f"No '{ref.quantization}' file for '{ref.name}' (available: {labels})"
