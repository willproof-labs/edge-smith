"""Installation of llama.cpp backends from verified GitHub release archives.

For each backend, the release assets matching ``config/engines.toml`` are downloaded,
checked against the SHA-256 digest GitHub publishes, extracted into a staging directory and
only then swapped into ``engines/<name>/``: a failed or tampered download never leaves a
half-installed engine. ``engines/manifest.json`` records the release and the digests.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any

from edge_smith.config import EngineCatalog, EngineSpec, SecurityPolicy
from edge_smith.engines.archive import extract_archive
from edge_smith.engines.release import Release, ReleaseAsset, ReleaseSource
from edge_smith.errors import EdgeSmithError, EngineError, IntegrityError
from edge_smith.integrity import sha256_file, verify_sha256


class InstallStatus(Enum):
    """What happened to one engine."""

    INSTALLED = "installed"
    UP_TO_DATE = "up to date"
    UNSUPPORTED = "no build for this system"
    FAILED = "failed"


@dataclass(frozen=True)
class InstallOutcome:
    """The result of installing one engine."""

    name: str
    status: InstallStatus
    message: str = ""


class EngineManifest:
    """``engines/manifest.json``: which release of each engine is installed."""

    def __init__(self, path: Path) -> None:
        """Load the manifest if it exists."""
        self.path = path
        self.engines: dict[str, dict[str, Any]] = {}
        if path.is_file():
            self.engines = json.loads(path.read_text(encoding="utf-8")).get("engines", {})

    def tag(self, name: str) -> str | None:
        """Return the installed release tag of engine ``name``, if any."""
        entry = self.engines.get(name)
        return str(entry["tag"]) if entry else None

    def record(self, name: str, entry: dict[str, Any]) -> None:
        """Store the entry of one engine and save the file."""
        self.engines[name] = entry
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"engines": dict(sorted(self.engines.items()))}
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def select_assets(release: Release, patterns: Iterable[str]) -> list[ReleaseAsset]:
    """Return exactly one asset per pattern.

    Raises:
        EngineError: When a pattern matches no asset or several assets.
    """
    selected = []
    for pattern in patterns:
        regex = re.compile(pattern)
        matches = [item for item in release.assets if regex.search(item.name)]
        if not matches:
            raise EngineError(f"no asset of release {release.tag} matches {pattern!r}")
        if len(matches) > 1:
            names = ", ".join(item.name for item in matches)
            raise EngineError(f"several assets match {pattern!r}: {names}")
        selected.append(matches[0])
    return selected


class EngineInstaller:
    """Install the llama.cpp backends listed in the engine catalog.

    Args:
        catalog: Backends and their asset patterns.
        policy: Security policy (digest requirement).
        engines_dir: Destination ``engines/`` directory.
        source: Where releases are read from.
        system: ``windows``, ``linux`` or ``macos``.
        clock: Returns today's date.
    """

    def __init__(
        self,
        catalog: EngineCatalog,
        policy: SecurityPolicy,
        engines_dir: Path,
        source: ReleaseSource,
        system: str,
        clock: Callable[[], date] = date.today,
    ) -> None:
        """Store the collaborators."""
        self._catalog = catalog
        self._policy = policy
        self._dir = engines_dir
        self._source = source
        self._system = system
        self._clock = clock
        self.manifest = EngineManifest(engines_dir / "manifest.json")

    def _specs(self, names: Iterable[str] | None) -> list[EngineSpec]:
        engines = self._catalog.engines
        if names is None:
            return [spec for spec in engines.values() if spec.enabled]
        unknown = [name for name in names if name not in engines]
        if unknown:
            raise EngineError(f"Unknown engine(s): {', '.join(unknown)} (see engines.toml)")
        return [engines[name] for name in names]

    def install(
        self,
        names: Iterable[str] | None = None,
        force: bool = False,
        allow_unverified: bool = False,
    ) -> dict[str, InstallOutcome]:
        """Install engines (default: the enabled ones) and return one outcome per engine.

        Args:
            names: Engines to install, enabled or not; None means all enabled engines.
            force: Reinstall even when the installed release is already the requested one.
            allow_unverified: Accept assets for which GitHub publishes no digest.
        """
        specs = self._specs(names)
        release = self._source.get_release(self._catalog.repo, self._catalog.tag)
        return {
            spec.name: self._install_one(spec, release, force, allow_unverified) for spec in specs
        }

    def _install_one(
        self, spec: EngineSpec, release: Release, force: bool, allow_unverified: bool
    ) -> InstallOutcome:
        patterns = spec.asset_patterns(self._system)
        if not patterns:
            return InstallOutcome(spec.name, InstallStatus.UNSUPPORTED)
        target = self._dir / spec.name
        if not force and target.is_dir() and self.manifest.tag(spec.name) == release.tag:
            return InstallOutcome(spec.name, InstallStatus.UP_TO_DATE, release.tag)
        staging = self._dir / f".staging-{spec.name}"
        try:
            digests = self._fetch_and_extract(
                select_assets(release, patterns), staging, allow_unverified
            )
            shutil.rmtree(target, ignore_errors=True)
            staging.rename(target)
        except (EdgeSmithError, OSError) as error:
            return InstallOutcome(spec.name, InstallStatus.FAILED, str(error))
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        self.manifest.record(
            spec.name,
            {"tag": release.tag, "installed": self._clock().isoformat(), "sha256": digests},
        )
        return InstallOutcome(spec.name, InstallStatus.INSTALLED, release.tag)

    def _fetch_and_extract(
        self, assets: list[ReleaseAsset], staging: Path, allow_unverified: bool
    ) -> dict[str, str]:
        """Download, verify and extract every asset into ``staging``; return their digests."""
        shutil.rmtree(staging, ignore_errors=True)
        downloads = self._dir / ".downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        digests = {}
        for item in assets:
            if (
                item.digest is None
                and self._policy.require_release_digest
                and not allow_unverified
            ):
                raise IntegrityError(
                    f"{item.name}: the release publishes no SHA-256 digest; refusing to install "
                    "it (use --allow-unverified only if you trust this release)."
                )
            archive = downloads / item.name
            try:
                self._source.download(item, archive)
                if item.digest is not None:
                    verify_sha256(archive, item.digest)
                digests[item.name] = sha256_file(archive)
                extract_archive(archive, staging)
            finally:
                archive.unlink(missing_ok=True)
        return digests
