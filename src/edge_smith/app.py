"""Composition root: builds the objects of edge-smith and implements each command.

This is the only module that knows how the pieces fit together. Every collaborator that
touches the outside world (commands, operating system, Hugging Face, GitHub, clock) is
injected, so the whole application can be exercised in tests without a GPU or a network.
Each command method prints through ``out`` and returns a process exit code.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import date
from functools import cached_property
from pathlib import Path

from edge_smith.benchmarks.datasets import WikiTextDataset
from edge_smith.benchmarks.fidelity import FidelityBenchmark
from edge_smith.benchmarks.memory import MemoryProbe, PollingMemoryProbe
from edge_smith.benchmarks.placement import PlacementSweep, load_sweep
from edge_smith.benchmarks.speed import SpeedBenchmark
from edge_smith.config import (
    EngineCatalog,
    ModelCatalog,
    PrivacyPolicy,
    SecurityPolicy,
    load_engine_catalog,
    load_model_catalog,
    load_privacy_policy,
    load_results_settings,
    load_security_policy,
)
from edge_smith.engines.installer import EngineInstaller, EngineManifest, InstallStatus
from edge_smith.engines.llama_cpp import LlamaCppEngine, Placement
from edge_smith.engines.release import GitHubReleaseSource, ReleaseSource
from edge_smith.errors import EdgeSmithError, EngineError
from edge_smith.hardware.inventory import HardwareInventory, load_private_terms
from edge_smith.hardware.nvidia import NvidiaSmi
from edge_smith.integrity import sha256_file
from edge_smith.models.downloader import HubClient, HuggingFaceHubClient, ModelDownloader
from edge_smith.models.lockfile import ModelLock
from edge_smith.models.registry import ModelRegistry
from edge_smith.paths import ProjectPaths
from edge_smith.platforms import Platform, get_platform
from edge_smith.process import CommandRunner, SubprocessRunner
from edge_smith.programs.bench import ProgramBenchmark, read_inputs
from edge_smith.programs.lock import ProgramLock
from edge_smith.programs.session import minimal_environment
from edge_smith.programs.spec import ProgramCatalog, load_program_catalog
from edge_smith.report.markdown import MarkdownReport
from edge_smith.results.archive import ResultArchive, resolve_archive
from edge_smith.results.privacy import MachineIdentity, Redactor, SensitiveTerms
from edge_smith.results.store import ResultStore
from edge_smith.security.audit import SecurityAudit, Status
from edge_smith.security.commit_guard import CommitGuard
from edge_smith.security.hooks import install_commit_msg_hook

Output = Callable[[str], None]

#: The first model of the quick start: small enough for any machine with 8 GB of RAM.
QUICKSTART_MODEL = "gemma4-e2b"


class EdgeSmith:
    """The application: configuration, collaborators and commands.

    Args:
        paths: The project.
        runner: Runs external programs.
        platform: Operating-system adapter.
        out: Prints one line for the user.
        environ: Environment variables.
        hostname: Network name of the machine (kept private).
        home: Home directory of the user (kept private).
        clock: Returns today's date.
        hub: Hugging Face client; defaults to the official library.
        release_source: GitHub releases; defaults to the GitHub API.
        memory_probe: Peak memory probe; defaults to nvidia-smi plus psutil sampling.
    """

    def __init__(
        self,
        paths: ProjectPaths,
        runner: CommandRunner,
        platform: Platform,
        out: Output = print,
        environ: Mapping[str, str] | None = None,
        hostname: str | None = None,
        home: Path | None = None,
        clock: Callable[[], date] = date.today,
        hub: HubClient | None = None,
        release_source: ReleaseSource | None = None,
        memory_probe: MemoryProbe | None = None,
    ) -> None:
        """Store the collaborators; heavier objects are built on first use."""
        self.paths = paths
        self.runner = runner
        self.platform = platform
        self.out = out
        self.environ = os.environ if environ is None else environ
        self.hostname = hostname if hostname is not None else socket.gethostname()
        self.home = home or Path.home()
        self.clock = clock
        self._hub = hub
        self._release_source = release_source
        self._memory_probe = memory_probe
        self._verified: set[Path] = set()

    @classmethod
    def from_environment(cls) -> EdgeSmith:
        """Build the application for the project the current directory belongs to."""
        runner = SubprocessRunner()
        return cls(ProjectPaths.discover(), runner, get_platform(runner=runner))

    # ------------------------------------------------------------------------------------
    # Configuration and shared collaborators
    # ------------------------------------------------------------------------------------
    @cached_property
    def security_policy(self) -> SecurityPolicy:
        """``config/security.toml``."""
        return load_security_policy(self.paths.config_dir / "security.toml")

    @cached_property
    def privacy_policy(self) -> PrivacyPolicy:
        """``config/privacy.toml``."""
        return load_privacy_policy(self.paths.config_dir / "privacy.toml")

    @cached_property
    def engine_catalog(self) -> EngineCatalog:
        """``config/engines.toml``."""
        return load_engine_catalog(self.paths.config_dir / "engines.toml")

    @cached_property
    def model_catalog(self) -> ModelCatalog:
        """``config/models.toml``."""
        return load_model_catalog(self.paths.config_dir / "models.toml")

    @cached_property
    def identity(self) -> MachineIdentity:
        """The machine alias."""
        return MachineIdentity.load_or_create(self.paths.private_dir)

    @cached_property
    def redactor(self) -> Redactor:
        """Redactor loaded with every sensitive term known on this machine."""
        terms = SensitiveTerms.collect(
            paths=self.paths,
            home=self.home,
            hostname=self.hostname,
            environ=self.environ,
            extra=load_private_terms(self.paths.private_dir / "hardware-full.json"),
        )
        return Redactor(terms, self.privacy_policy.redact_json_keys)

    @cached_property
    def store(self) -> ResultStore:
        """Published results."""
        return ResultStore(self.paths.results_dir, self.redactor)

    @cached_property
    def registry(self) -> ModelRegistry:
        """Downloaded models."""
        return ModelRegistry(self.paths.models_dir)

    @cached_property
    def lock(self) -> ModelLock:
        """Model fingerprints."""
        return ModelLock(
            self.paths.model_lock_file,
            self.paths.models_dir,
            self.security_policy.allowed_model_extensions,
            clock=self.clock,
        )

    @cached_property
    def guard(self) -> CommitGuard:
        """The commit guard."""
        return CommitGuard(self.paths.root, self.redactor, self.runner)

    @property
    def hub(self) -> HubClient:
        """Hugging Face client."""
        return self._hub or HuggingFaceHubClient()

    def engine(self, name: str) -> LlamaCppEngine:
        """Return an installed engine by name, with the release recorded at install time."""
        release = EngineManifest(self.paths.engines_dir / "manifest.json").tag(name)
        return LlamaCppEngine(name, self.paths.engines_dir / name, self.runner, release)

    def installed_engines(self) -> dict[str, LlamaCppEngine]:
        """Return the engines present in ``engines/``, in catalog order."""
        return {
            name: self.engine(name)
            for name in self.engine_catalog.engines
            if (self.paths.engines_dir / name).is_dir()
        }

    def verified_model(self, reference: str) -> Path:
        """Resolve a model reference and check its fingerprint (once per session).

        Hashing gigabytes takes seconds; a sweep or a quick start uses the same file many
        times, so each file is verified the first time it is used in this process.
        """
        path = self.registry.resolve(reference)
        if path not in self._verified:
            self.lock.verify(path)
            self._verified.add(path)
        return path

    def default_engine(self) -> LlamaCppEngine:
        """Return the first installed engine of the catalog (CUDA first when installed)."""
        installed = self.installed_engines()
        if not installed:
            raise EngineError("No engine installed. Run: edge-smith engines install")
        return next(iter(installed.values()))

    def _forget_redactor(self) -> None:
        """Drop the redactor and the objects built with it, so they pick up new terms."""
        for name in ("redactor", "store", "guard"):
            self.__dict__.pop(name, None)

    def _memory(self) -> MemoryProbe:
        return self._memory_probe or PollingMemoryProbe(NvidiaSmi(self.runner))

    # ------------------------------------------------------------------------------------
    # Set-up
    # ------------------------------------------------------------------------------------
    def init(self) -> int:
        """Create the alias, an owner-only API key, the commit hook and the inventory."""
        self.paths.private_dir.mkdir(parents=True, exist_ok=True)
        self.platform.restrict_to_owner(self.paths.private_dir)
        self.out(f"Machine alias: {self.identity.alias} (private/machine.toml)")
        key = self.paths.private_dir / "api.key"
        if not key.is_file():
            key.write_text(secrets.token_urlsafe(32) + "\n", encoding="utf-8")
        self.platform.restrict_to_owner(key)
        self.out("API key for local servers: private/api.key (owner only)")
        if (self.paths.root / ".git").is_dir():
            self._install_hooks()
        return self.hardware()

    def hardware(self) -> int:
        """Inventory the machine: full record in private/, summary in results/hardware/."""
        inventory = HardwareInventory(self.platform, NvidiaSmi(self.runner), self.hostname)
        report = inventory.collect()
        report.save_private(self.paths.private_dir / "hardware-full.json")
        self._forget_redactor()  # the inventory added identifying values
        summary = report.public_summary(self.privacy_policy, self.identity.alias, self.clock())
        target = self.paths.results_dir / "hardware" / f"{self.identity.alias}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.redactor.data(summary), indent=2) + "\n", "utf-8")
        self.out("Full inventory (private, never versioned): private/hardware-full.json")
        self.out(f"Public summary: results/hardware/{target.name} (see 'results archive')")
        if report.facts.on_ac_power is False:
            self.out("warning: running on battery; plug the charger in before benchmarking")
        return 0

    # ------------------------------------------------------------------------------------
    # Engines, models, datasets
    # ------------------------------------------------------------------------------------
    def engines_install(
        self, names: Iterable[str] | None, force: bool = False, allow_unverified: bool = False
    ) -> int:
        """Install llama.cpp backends from verified release archives."""
        installer = EngineInstaller(
            self.engine_catalog,
            self.security_policy,
            self.paths.engines_dir,
            self._release_source or GitHubReleaseSource(self.environ),
            self.platform.name,
            self.clock,
        )
        outcomes = installer.install(list(names) if names else None, force, allow_unverified)
        for outcome in outcomes.values():
            detail = f" ({outcome.message})" if outcome.message else ""
            self.out(f"{outcome.name:10} {outcome.status.value}{detail}")
        if self.platform.name == "windows":
            self.out("Then, as administrator: edge-smith security harden-firewall")
        failed = any(o.status is InstallStatus.FAILED for o in outcomes.values())
        return 1 if failed else 0

    def engines_list(self) -> int:
        """List the engines of the catalog with their installation state."""
        manifest = EngineManifest(self.paths.engines_dir / "manifest.json")
        for name, spec in self.engine_catalog.engines.items():
            supported = "yes" if spec.asset_patterns(self.platform.name) else "no build"
            state = manifest.tag(name) or "not installed"
            enabled = "enabled" if spec.enabled else "disabled"
            self.out(f"{name:10} {enabled:9} {supported:9} {state}")
        return 0

    def engines_devices(self, name: str) -> int:
        """Show the devices an engine can use, with their llama.cpp names."""
        for device in self.engine(name).list_devices():
            self.out(f"{device.name:10} {device.description} ({device.total_mib} MiB)")
        return 0

    def models_download(self, names: Iterable[str] | None, allow_untrusted: bool = False) -> int:
        """Download models (default: the enabled ones) and record their fingerprints."""
        downloader = ModelDownloader(
            self.model_catalog, self.security_policy, self.paths.models_dir, self.lock, self.hub
        )
        selected = list(names) if names else [m.name for m in self.model_catalog.enabled()]
        for name in selected:
            files = downloader.download(name, allow_untrusted)
            self.out(f"{name}: {', '.join(path.name for path in files)}")
        return 0

    def models_verify(self) -> int:
        """Re-hash every model file and compare it with the lock file."""
        failures = 0
        for key in self.lock.entries:
            try:
                self.lock.verify(self.paths.models_dir / key)
                self.out(f"OK    {key}")
            except (EdgeSmithError, OSError) as error:
                failures += 1
                self.out(f"FAIL  {key}: {error}")
        for path in self.lock.unrecorded_files():
            self.out(f"WARN  {path.relative_to(self.paths.models_dir)}: no fingerprint")
        return 1 if failures else 0

    def models_list(self) -> int:
        """List downloaded model files by reference."""
        references = self.registry.available()
        for reference in references:
            self.out(str(reference))
        if not references:
            self.out("No model downloaded. Run: edge-smith models download")
        return 0

    def datasets_prepare(self) -> int:
        """Download WikiText-2 for the fidelity benchmark."""
        path = WikiTextDataset(self.paths.datasets_dir, self.hub).prepare()
        self.out(f"WikiText-2 ready: {path.relative_to(self.paths.root).as_posix()}")
        return 0

    # ------------------------------------------------------------------------------------
    # Benchmarks and reports
    # ------------------------------------------------------------------------------------
    def bench_speed(
        self,
        model: str,
        engine: str | None,
        placement: Placement,
        prompt: int = 512,
        generate: int = 128,
        reps: int = 5,
    ) -> int:
        """Measure the speed of one model with one placement."""
        path = self.verified_model(model)
        selected = self.engine(engine) if engine else self.default_engine()
        benchmark = SpeedBenchmark(self.store, self.identity.alias, self._memory(), self.clock)
        record = benchmark.run(
            selected, model, path, placement, prompt=prompt, generate=generate, reps=reps
        )
        self._print_speed(record.metrics, record.notes)
        return 1 if "failed:" in record.notes else 0

    def _print_speed(self, metrics: Mapping[str, float | None], notes: str) -> None:
        if "failed:" in notes:
            self.out(notes)
            return
        self.out(
            f"prompt {metrics.get('pp_tokens_per_s')} t/s, "
            f"generation {metrics.get('tg_tokens_per_s')} t/s, "
            f"VRAM peak {metrics.get('vram_peak_mb')} MB "
            f"(run processes {metrics.get('vram_process_peak_mb')} MB)"
        )

    def bench_fidelity(
        self,
        model: str,
        reference: str,
        engine: str | None,
        placement: Placement,
        chunks: int | None,
    ) -> int:
        """Compare a quantization with its reference (perplexity and KL-divergence)."""
        candidate_path = self.verified_model(model)
        reference_path = self.verified_model(reference)
        text = WikiTextDataset(self.paths.datasets_dir, self.hub).prepare()
        benchmark = FidelityBenchmark(
            self.store, self.identity.alias, self.paths.datasets_dir / "kld", self.clock
        )
        record = benchmark.compare(
            self.engine(engine) if engine else self.default_engine(),
            candidate=(model, candidate_path),
            reference=(reference, reference_path),
            text_file=text,
            placement=placement,
            chunks=chunks,
        )
        metrics = record.metrics
        self.out(
            f"PPL {metrics['ppl']}, mean KLD {metrics['kld']}, "
            f"same top token {metrics['same_top_p']} %"
        )
        return 0

    def sweep(self, name_or_path: str) -> int:
        """Run a placement sweep from ``config/sweeps/<name>.toml`` or a file path."""
        candidate = Path(name_or_path)
        path = candidate if candidate.is_file() else self.paths.sweeps_dir / f"{name_or_path}.toml"
        definition = load_sweep(path)
        for engine in definition.engines:
            self.engine(engine).tool("llama-bench")  # fail early when an engine is missing
        speed = SpeedBenchmark(self.store, self.identity.alias, self._memory(), self.clock)
        records = PlacementSweep(speed, self.registry, self.installed_engines()).run(definition)
        for record in records:
            label = record.placement.get("label")
            tg = record.metrics.get("tg_tokens_per_s")
            self.out(f"{record.engine:8} {record.model:24} {label!s:32} {tg} t/s")
        return self.report()

    # ------------------------------------------------------------------------------------
    # Local programs
    # ------------------------------------------------------------------------------------
    @cached_property
    def program_catalog(self) -> ProgramCatalog:
        """The programs of ``config/programs.toml``."""
        return load_program_catalog(self.paths.programs_file)

    @cached_property
    def program_lock(self) -> ProgramLock:
        """Fingerprints of the programs' files."""
        return ProgramLock(self.paths.program_lock_file)

    def programs_list(self) -> int:
        """Print every declared program and whether it is fingerprinted."""
        programs = self.program_catalog.programs
        if not programs:
            self.out("No program declared: add one to config/programs.toml (see the guide).")
        for spec in programs:
            state = (
                "fingerprinted"
                if self.program_lock.is_recorded(spec.name)
                else "not yet fingerprinted"
            )
            self.out(f"{spec.name:24} {spec.kind.value:10} {state:22} {spec.description}")
        return 0

    def programs_trust(self, name: str) -> int:
        """Accept the current files of a program as its new reference."""
        spec = self.program_catalog.get(name)
        files = spec.fingerprint_files(self.paths.root, sys.executable)
        fingerprint = self.program_lock.trust(name, files)
        self.out(f"{name}: fingerprints recorded ({fingerprint})")
        return 0

    def _inputs_file(self, inputs: Path) -> Path:
        """Find an inputs file from the current directory, then from the project root."""
        if inputs.is_file() or inputs.is_absolute():
            return inputs
        return self.paths.root / inputs

    def bench_program(self, name: str, inputs: Path, limit: int | None = None) -> int:
        """Measure a local program on a batch of inputs (speed and peak memory)."""
        spec = self.program_catalog.get(name)
        files = spec.fingerprint_files(self.paths.root, sys.executable)
        first_use = not self.program_lock.is_recorded(name)
        fingerprint = self.program_lock.check(name, files)
        if not files:
            self.out(f"warning: {name} is not fingerprinted; list its files in 'fingerprint'")
        elif first_use:
            self.out(f"Fingerprints recorded for {name}: {fingerprint}")
        path = self._inputs_file(inputs)
        lines = read_inputs(path, limit)
        benchmark = ProgramBenchmark(self.store, self.identity.alias, self.clock)
        run = benchmark.run(
            spec,
            spec.argv(self.paths.root, sys.executable),
            self.paths.root,
            minimal_environment(self.environ, spec.env),
            inputs=lines,
            inputs_label={"inputs": path.name, "inputs_sha256": sha256_file(path)[:12]},
            fingerprint=fingerprint,
        )
        record = run.record
        if record.notes:
            self.out(record.notes)
            return 1
        metrics = record.metrics
        self.out(
            f"{name}: {metrics['n_inputs']} inputs, first answer {metrics['first_response_s']} s, "
            f"p50 {metrics['latency_p50_ms']} ms, p95 {metrics['latency_p95_ms']} ms, "
            f"{metrics['throughput_per_s']} inputs/s, peak memory {metrics['peak_rss_mb']} MB"
        )
        return 0

    def report(self) -> int:
        """Regenerate ``results/REPORT.md``."""
        text = MarkdownReport(self.store, self.paths.results_dir / "hardware").render()
        target = self.paths.results_dir / "REPORT.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        self.out("Report written: results/REPORT.md")
        return 0

    def results_mine(self) -> int:
        """Print the result files measured by this machine, relative to ``results/``.

        Used by the Ansible ``collect`` playbook to fetch only each machine's own files.
        """
        alias = self.identity.alias
        results = self.paths.results_dir
        files = sorted(
            path.relative_to(results).as_posix()
            for path in results.rglob(f"{alias}.*")
            if path.is_file() and path.suffix in {".json", ".jsonl"}
        )
        for name in files:
            self.out(name)
        return 0

    def results_archive(self, dry_run: bool = False) -> int:
        """Copy the local results to the archive, then rebuild the archive's report."""
        settings = load_results_settings(self.paths.results_settings_file)
        archive = resolve_archive(self.paths.root, settings, self.environ)
        summary = ResultArchive(archive, self.redactor).add(
            self.paths.results_dir, dry_run=dry_run
        )
        verb = "would add" if dry_run else "added"
        self.out(
            f"{summary.files} result file(s) checked, {verb} {summary.new_records} new "
            f"record(s) to {archive}"
        )
        if dry_run:
            return 0
        report = MarkdownReport(ResultStore(archive, self.redactor), archive / "hardware")
        (archive / "REPORT.md").write_text(report.render(), encoding="utf-8")
        self.out("Report written: REPORT.md in the archive. Review it, then commit there.")
        return 0

    def quickstart(self, dry_run: bool = False) -> int:
        """Run the first complete experiment, step by step."""
        q4, q8 = f"{QUICKSTART_MODEL}:Q4_K_M", f"{QUICKSTART_MODEL}:Q8_0"
        steps: list[tuple[str, Callable[[], int]]] = [
            ("hardware", self.hardware),
            ("engines install", lambda: self.engines_install(None)),
            (
                f"models download {QUICKSTART_MODEL}",
                lambda: self.models_download([QUICKSTART_MODEL]),
            ),
            ("datasets prepare", self.datasets_prepare),
            (f"bench speed {q4} (every installed engine)", lambda: self._speed_everywhere(q4)),
            (f"bench fidelity {q4} --reference {q8}", lambda: self._fidelity_default(q4, q8)),
            ("report", self.report),
        ]
        for number, (title, step) in enumerate(steps, start=1):
            self.out(f"[{number}/{len(steps)}] edge-smith {title}")
            if dry_run:
                continue
            try:
                failed = step() != 0
            except EdgeSmithError as error:
                self.out(f"error: {error}")
                failed = True
            if failed:
                self.out(f"Step '{title}' failed; fix it, then run 'edge-smith {title}' again.")
                return 1
        return 0

    def _fidelity_default(self, model: str, reference: str) -> int:
        return self.bench_fidelity(model, reference, None, Placement(), chunks=20)

    def _speed_everywhere(self, model: str) -> int:
        codes = []
        for name in self.installed_engines():
            self.out(f"  engine {name}")
            codes.append(self.bench_speed(model, name, Placement()))
        return 0 if any(code == 0 for code in codes) else 1

    # ------------------------------------------------------------------------------------
    # Security
    # ------------------------------------------------------------------------------------
    def security_audit(self, deep: bool = False) -> int:
        """Run the security audit; exit code 1 when a check fails."""
        audit = SecurityAudit(
            self.paths,
            self.security_policy,
            self.platform,
            self.guard,
            self.runner,
            self.engine_catalog,
            self.model_catalog,
        )
        findings = audit.run(deep=deep)
        for finding in findings:
            self.out(f"[{finding.status.value:4}] {finding.check:20} {finding.detail}")
        return 1 if any(f.status is Status.FAIL for f in findings) else 0

    def harden_firewall(self, remove: bool = False) -> int:
        """Block (or unblock) network access of every engine binary."""
        if remove:
            self.platform.unblock_network()
            self.out("edge-smith firewall rules removed")
            return 0
        suffix = self.platform.executable_suffix or ""
        binaries = sorted(
            path
            for path in self.paths.engines_dir.rglob(f"*{suffix}" if suffix else "*")
            if path.is_file() and (suffix or os.access(path, os.X_OK))
        )
        if not binaries:
            raise EngineError("No engine binary found. Run: edge-smith engines install")
        self.platform.block_network(binaries)
        self.out(f"{len(binaries)} binaries blocked (rule name 'edge-smith')")
        return 0

    def install_hook(self) -> int:
        """Install the git hooks: privacy guard (pre-commit) and conventions (commit-msg)."""
        self._install_hooks()
        return 0

    def _install_hooks(self) -> None:
        self.out(f"Commit guard installed: {self.guard.install_hook().name}")
        hook = install_commit_msg_hook(self.paths.root)
        self.out(f"Commit conventions installed: {hook.name}")

    def run_guard(self, scan_all: bool = False) -> int:
        """Check staged (or all tracked) files for private information."""
        leaks = self.guard.scan_tracked() if scan_all else self.guard.scan_staged()
        for leak in leaks:
            self.out(str(leak))
        if leaks:
            self.out(f"{len(leaks)} occurrence(s) of private information: commit refused.")
            return 1
        self.out("No private information found.")
        return 0
