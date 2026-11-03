"""Security audit of the lab: one read-only check per risk, each with a clear verdict.

Run it with ``edge-smith security audit`` (``--deep`` also re-hashes every model). Nothing is
changed: each finding says what to do.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from edge_smith.config import EngineCatalog, ModelCatalog, SecurityPolicy
from edge_smith.engines.installer import EngineManifest
from edge_smith.errors import EdgeSmithError
from edge_smith.models.lockfile import ModelLock
from edge_smith.paths import ProjectPaths
from edge_smith.platforms.base import FirewallSupport, Platform
from edge_smith.process import CommandRunner
from edge_smith.security.commit_guard import CommitGuard

#: The Docker daemon API without TLS: anyone who reaches it controls the machine.
DOCKER_PLAINTEXT_PORT = 2375


class Status(Enum):
    """Verdict of one check, from best to worst."""

    OK = "OK"
    INFO = "INFO"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass(frozen=True)
class Finding:
    """The result of one check."""

    status: Status
    check: str
    detail: str


class SecurityAudit:
    """Check the machine and the repository against the security policy.

    Args:
        paths: The project.
        policy: The security policy.
        platform: The operating-system adapter.
        guard: The commit guard (for the hook and tracked-file checks).
        runner: Runs git.
        engines: The engine catalog, to check that the llama.cpp build is pinned.
        models: The model catalog, to check that enabled models are pinned.
    """

    def __init__(
        self,
        paths: ProjectPaths,
        policy: SecurityPolicy,
        platform: Platform,
        guard: CommitGuard,
        runner: CommandRunner,
        engines: EngineCatalog | None = None,
        models: ModelCatalog | None = None,
    ) -> None:
        """Store the collaborators."""
        self._paths = paths
        self._policy = policy
        self._platform = platform
        self._guard = guard
        self._runner = runner
        self._engines = engines
        self._models = models

    def run(self, deep: bool = False) -> list[Finding]:
        """Run every check; ``deep`` also verifies every model fingerprint."""
        checks: list[Callable[[], Finding]] = [
            self._network_exposure,
            self._engine_firewall,
            self._engine_integrity,
            self._model_formats,
            self._model_lock,
            self._pinned_versions,
            self._api_key,
            self._commit_guard,
            self._tracked_files,
            self._published_hardware,
            self._git_identity,
            self._dependency_lock,
        ]
        if deep:
            checks.append(self._model_fingerprints)
        return [check() for check in checks]

    # --- network -------------------------------------------------------------------------
    def _network_exposure(self) -> Finding:
        name = "network exposure"
        sockets = self._platform.listening_sockets()
        watched = set(self._policy.watched_ports)
        docker = [s for s in sockets if s.port == DOCKER_PLAINTEXT_PORT]
        if docker:
            return Finding(
                Status.FAIL, name, "Docker API open without TLS on port 2375: disable it"
            )
        exposed = [s for s in sockets if s.port in watched and not s.is_loopback]
        if exposed:
            where = ", ".join(f"{s.process or '?'} on {s.address}:{s.port}" for s in exposed)
            return Finding(Status.FAIL, name, f"reachable from the network: {where}")
        return Finding(Status.OK, name, "no AI service listens outside 127.0.0.1")

    def _engine_firewall(self) -> Finding:
        name = "engine firewall"
        binaries = self._engine_binaries()
        support = self._platform.firewall_support
        if not binaries:
            return Finding(Status.INFO, name, "no engine installed")
        if support is FirewallSupport.NONE:
            return Finding(
                Status.INFO,
                name,
                "no per-program firewall on this system: keep servers on loopback",
            )
        if support is FirewallSupport.INBOUND:
            return Finding(Status.INFO, name, "macOS blocks inbound only: run harden-firewall")
        rules = self._platform.firewall_rule_count() or 0
        if rules >= 2 * len(binaries):
            return Finding(Status.OK, name, f"{len(binaries)} binaries blocked in and out")
        return Finding(
            Status.FAIL,
            name,
            f"{rules} rules for {len(binaries)} binaries: run "
            "'edge-smith security harden-firewall' from an administrator terminal",
        )

    def _engine_binaries(self) -> list[str]:
        engines = self._paths.engines_dir
        if not engines.is_dir():
            return []
        suffix = self._platform.executable_suffix
        return sorted(
            str(path)
            for path in engines.rglob(f"*{suffix}" if suffix else "llama-*")
            if path.is_file() and not path.name.startswith(".")
        )

    # --- engines and models ----------------------------------------------------------------
    def _engine_integrity(self) -> Finding:
        name = "engine integrity"
        engines_dir = self._paths.engines_dir
        installed = (
            sorted(p.name for p in engines_dir.iterdir() if p.is_dir() and p.name[0] != ".")
            if engines_dir.is_dir()
            else []
        )
        manifest = EngineManifest(engines_dir / "manifest.json")
        unverified = [e for e in installed if not manifest.engines.get(e, {}).get("sha256")]
        if not installed:
            return Finding(Status.INFO, name, "no engine installed")
        if unverified:
            return Finding(
                Status.WARN, name, f"installed without digests: {', '.join(unverified)}"
            )
        return Finding(Status.OK, name, f"{len(installed)} engine(s) verified at install time")

    def _model_files(self) -> list[str]:
        models = self._paths.models_dir
        if not models.is_dir():
            return []
        return sorted(
            str(path.relative_to(models))
            for path in models.rglob("*")
            if path.is_file() and ".cache" not in path.relative_to(models).parts
        )

    def _model_formats(self) -> Finding:
        name = "model formats"
        allowed = self._policy.allowed_model_extensions
        forbidden = [f for f in self._model_files() if not f.lower().endswith(tuple(allowed))]
        if forbidden:
            return Finding(Status.FAIL, name, f"forbidden files: {', '.join(forbidden[:5])}")
        return Finding(Status.OK, name, f"only {', '.join(sorted(allowed))} files in models/")

    def _lock(self) -> ModelLock:
        return ModelLock(
            self._paths.model_lock_file,
            self._paths.models_dir,
            self._policy.allowed_model_extensions,
        )

    def _model_lock(self) -> Finding:
        name = "model lock"
        if not self._paths.models_dir.is_dir():
            return Finding(Status.INFO, name, "no model downloaded")
        allowed = tuple(self._policy.allowed_model_extensions)
        missing = [p.name for p in self._lock().unrecorded_files() if p.name.endswith(allowed)]
        if missing:
            return Finding(
                Status.WARN,
                name,
                f"{len(missing)} file(s) not downloaded by edge-smith: {', '.join(missing[:5])}",
            )
        return Finding(Status.OK, name, "every model file has a recorded fingerprint")

    def _pinned_versions(self) -> Finding:
        """Engines and models must not follow whatever their publisher calls latest."""
        name = "pinned versions"
        if self._engines is None or self._models is None:
            return Finding(Status.INFO, name, "catalogs not loaded")
        floating = []
        if self._engines.tag == "latest":
            floating.append("engines.toml tag 'latest' (pin a build such as b11960)")
        unpinned = [model.name for model in self._models.enabled() if not model.revision]
        if unpinned:
            floating.append(
                "models.toml without revision (copy it from models.lock.json): "
                + ", ".join(unpinned)
            )
        if floating:
            return Finding(Status.WARN, name, "; ".join(floating))
        return Finding(Status.OK, name, "llama.cpp build and every enabled model are pinned")

    def _model_fingerprints(self) -> Finding:
        name = "model fingerprints"
        lock = self._lock()
        bad = []
        for key in lock.entries:
            try:
                lock.verify(self._paths.models_dir / key)
            except (EdgeSmithError, OSError):
                bad.append(key)
        if bad:
            return Finding(Status.FAIL, name, f"modified or missing: {', '.join(bad[:5])}")
        return Finding(Status.OK, name, f"{len(lock.entries)} file(s) match their fingerprint")

    # --- secrets and privacy -----------------------------------------------------------------
    def _api_key(self) -> Finding:
        name = "API key"
        key = self._paths.private_dir / "api.key"
        if not key.is_file():
            return Finding(
                Status.INFO, name, "no local API key yet (created by 'edge-smith init')"
            )
        if self._platform.is_owner_only(key):
            return Finding(Status.OK, name, "readable by its owner only")
        return Finding(Status.FAIL, name, "readable by other users: run 'edge-smith init' again")

    def _commit_guard(self) -> Finding:
        name = "commit guard"
        if self._guard.hook_installed():
            return Finding(Status.OK, name, "every commit is checked for private information")
        return Finding(Status.FAIL, name, "hook missing: run 'edge-smith security install-hook'")

    def _tracked_files(self) -> Finding:
        name = "tracked files"
        try:
            leaks = self._guard.scan_tracked()
        except EdgeSmithError as error:
            return Finding(Status.INFO, name, f"not a git repository? ({error})")
        if leaks:
            return Finding(
                Status.FAIL, name, f"{len(leaks)} occurrence(s): run 'edge-smith guard --all'"
            )
        return Finding(Status.OK, name, "no private information in versioned files")

    def _published_hardware(self) -> Finding:
        name = "published hardware"
        results = self._paths.results_dir
        files = [p for p in results.rglob("*") if p.is_file()] if results.is_dir() else []
        named = [p.name for p in files if self._guard.scan_text(p.name, "")]
        if named:
            return Finding(Status.FAIL, name, f"file names reveal the machine: {', '.join(named)}")
        return Finding(Status.OK, name, "result files are named after the machine alias")

    def _git_identity(self) -> Finding:
        name = "git identity"
        result = self._runner.run(["git", "-C", str(self._paths.root), "config", "user.email"])
        email = result.stdout.strip()
        if not result.ok or not email:
            return Finding(Status.INFO, name, "no git e-mail configured")
        if "noreply" in email:
            return Finding(Status.OK, name, "commits use a no-reply address")
        return Finding(
            Status.WARN, name, "commits carry a personal e-mail; prefer GitHub's no-reply address"
        )

    def _dependency_lock(self) -> Finding:
        name = "dependency lock"
        if (self._paths.root / "poetry.lock").is_file():
            return Finding(Status.OK, name, "poetry.lock pins every Python dependency and hash")
        return Finding(Status.WARN, name, "poetry.lock missing: run 'poetry lock' and commit it")
