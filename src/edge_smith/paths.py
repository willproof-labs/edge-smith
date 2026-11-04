"""Locations of every directory and file of an edge-smith project.

All other modules receive a :class:`ProjectPaths` instead of building paths themselves, so
the layout of the project is defined in exactly one place.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from edge_smith.errors import ProjectNotFoundError

#: Environment variable that points to the project root, overriding discovery.
HOME_VARIABLE = "EDGE_SMITH_HOME"


@dataclass(frozen=True)
class ProjectPaths:
    """The directory layout of one edge-smith project.

    Attributes:
        root: The project root, which contains ``pyproject.toml`` and ``config/``.
    """

    root: Path

    @property
    def config_dir(self) -> Path:
        """Versioned configuration files (TOML) and the model lock file."""
        return self.root / "config"

    @property
    def sweeps_dir(self) -> Path:
        """Declarative placement sweeps, one TOML file per experiment."""
        return self.config_dir / "sweeps"

    @property
    def models_dir(self) -> Path:
        """Downloaded GGUF models, one sub-directory per model name (never versioned)."""
        return self.root / "models"

    @property
    def engines_dir(self) -> Path:
        """Installed llama.cpp builds, one sub-directory per backend (never versioned)."""
        return self.root / "engines"

    @property
    def datasets_dir(self) -> Path:
        """Evaluation datasets such as WikiText-2 (never versioned)."""
        return self.root / "datasets"

    @property
    def results_dir(self) -> Path:
        """Privacy-filtered results of this machine (local; see ``results archive``)."""
        return self.root / "results"

    @property
    def private_dir(self) -> Path:
        """Machine inventory, alias, notes and deny list (never versioned)."""
        return self.root / "private"

    @property
    def model_lock_file(self) -> Path:
        """SHA-256 fingerprints of every model file, recorded on first download."""
        return self.config_dir / "models.lock.json"

    @property
    def results_settings_file(self) -> Path:
        """Where ``edge-smith results archive`` copies the results (versioned default)."""
        return self.config_dir / "results.toml"

    @property
    def programs_file(self) -> Path:
        """Local programs that ``edge-smith bench program`` can measure."""
        return self.config_dir / "programs.toml"

    @property
    def program_lock_file(self) -> Path:
        """SHA-256 fingerprints of program files (private: they name local paths)."""
        return self.private_dir / "programs.lock.json"

    def is_project(self) -> bool:
        """Return True when the root looks like an edge-smith project."""
        return (self.root / "pyproject.toml").is_file() and self.config_dir.is_dir()

    @classmethod
    def discover(
        cls,
        start: Path | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> ProjectPaths:
        """Find the project, from ``EDGE_SMITH_HOME`` or by walking up from ``start``.

        Args:
            start: Directory to start from; defaults to the current working directory.
            environ: Environment variables; defaults to ``os.environ``.

        Returns:
            The paths of the project that was found.

        Raises:
            ProjectNotFoundError: When no project root can be found.
        """
        env = os.environ if environ is None else environ
        if HOME_VARIABLE in env:
            candidate = cls(Path(env[HOME_VARIABLE]).expanduser().resolve())
            if candidate.is_project():
                return candidate
            raise ProjectNotFoundError(
                f"{HOME_VARIABLE} does not point to an edge-smith project: {candidate.root}"
            )
        origin = (start or Path.cwd()).resolve()
        for directory in (origin, *origin.parents):
            candidate = cls(directory)
            if candidate.is_project():
                return candidate
        raise ProjectNotFoundError(
            "No edge-smith project found here or in a parent directory. "
            f"Run edge-smith from the repository, or set {HOME_VARIABLE}."
        )
