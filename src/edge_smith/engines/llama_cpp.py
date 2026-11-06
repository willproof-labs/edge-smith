"""Thin, typed wrappers around the llama.cpp command-line tools.

edge-smith does not reimplement any measurement: speed comes from ``llama-bench`` and
fidelity from ``llama-perplexity``. This module only builds their command lines from a
:class:`Placement` and parses their output into dataclasses.

A placement describes how a model is spread over the devices of the machine (discrete GPU,
integrated GPU, CPU). ``llama-bench`` and the other tools spell multi-value options
differently (``CUDA0/Vulkan0`` versus ``CUDA0,Vulkan0``), which :class:`Placement` hides.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from edge_smith.errors import EdgeSmithError, EngineError
from edge_smith.process import CommandRunner

SPLIT_MODES = frozenset({"none", "layer", "row"})
_DEVICE_LINE = re.compile(r"^\s*(\S+): (.+) \((\d+) MiB, (\d+) MiB free\)\s*$", re.MULTILINE)
_VERSION = re.compile(r"version:\s*(\d+)")
_NUMBER = r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
_PLUS_MINUS = r"\s*(?:±|\+/-)\s*"


# ---------------------------------------------------------------------------
# Devices and version
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Device:
    """A compute device as llama.cpp names it, e.g. ``CUDA0`` or ``Vulkan1``."""

    name: str
    description: str
    total_mib: int
    free_mib: int

    @property
    def backend(self) -> str:
        """The backend part of the name: ``CUDA``, ``Vulkan``, ``SYCL``..."""
        return self.name.rstrip("0123456789")


def parse_devices(output: str) -> list[Device]:
    """Parse the output of ``--list-devices``."""
    return [
        Device(name, description.strip(), int(total), int(free))
        for name, description, total, free in _DEVICE_LINE.findall(output)
    ]


#: Version, or version source, that nothing could establish.
UNKNOWN = "unknown"


@dataclass(frozen=True)
class EngineVersion:
    """A build tag and where it comes from.

    Attributes:
        tag: The build tag, e.g. ``b6990``, or ``unknown``.
        source: ``build`` (the binary named itself), ``install-manifest`` (the release
            recorded when the build was installed) or ``unknown``.
    """

    tag: str
    source: str


def _build_tag(number: object) -> str:
    """Return ``b<number>``, or ``unknown`` for build 0.

    Binaries compiled without their git history call themselves build 0: that names no
    version at all, and recording it as ``b0`` would make results look reproducible when
    they are not.
    """
    return f"b{number}" if str(number).isdigit() and int(str(number)) > 0 else "unknown"


def parse_version(output: str) -> str:
    """Return the build tag (``b6990``) from ``--version`` output, or ``unknown``."""
    match = _VERSION.search(output)
    return _build_tag(match.group(1)) if match else "unknown"


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------
def _number(value: float) -> str:
    return f"{value:g}"


@dataclass(frozen=True)
class Placement:
    """Where the layers and tensors of a model run.

    Attributes:
        devices: llama.cpp device names (``CUDA0``, ``Vulkan0``...) or ``("none",)`` for CPU
            only; None keeps llama.cpp's default (every available device).
        n_gpu_layers: Layers offloaded to the GPU devices (``-ngl``).
        split_mode: ``none``, ``layer`` or ``row`` (``-sm``).
        main_gpu: Index of the main device (``-mg``).
        tensor_split: Share of the model per device, e.g. ``(3, 1)`` (``-ts``).
        override_tensor: ``pattern=buffer`` rules such as ``ffn_.*=CPU`` (``-ot``).
        n_cpu_moe: Mixture-of-experts layers whose experts stay on the CPU (``-ncmoe``).
        threads: CPU threads (``-t``).
        flash_attn: Flash attention on or off (``-fa``).
        batch_size: Logical batch size (``-b``).
        ubatch_size: Physical batch size (``-ub``).
        rpc: ``host:port`` of llama.cpp RPC servers on other machines (``--rpc``).
    """

    devices: tuple[str, ...] | None = None
    n_gpu_layers: int | None = 99
    split_mode: str | None = None
    main_gpu: int | None = None
    tensor_split: tuple[float, ...] | None = None
    override_tensor: tuple[str, ...] = ()
    n_cpu_moe: int | None = None
    threads: int | None = None
    flash_attn: bool | None = None
    batch_size: int | None = None
    ubatch_size: int | None = None
    rpc: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Validate values that llama.cpp would otherwise reject late, or silently."""
        if self.split_mode is not None and self.split_mode not in SPLIT_MODES:
            raise ValueError(f"split_mode must be one of {sorted(SPLIT_MODES)}")
        if any(value < 0 for value in self.tensor_split or ()):
            raise ValueError("tensor_split values must be positive")
        if any("=" not in rule for rule in self.override_tensor):
            raise ValueError("override_tensor rules look like 'pattern=buffer', e.g. 'ffn_.*=CPU'")

    @classmethod
    def cpu_only(cls, threads: int | None = None) -> Placement:
        """Run everything on the CPU."""
        return cls(devices=("none",), n_gpu_layers=0, threads=threads)

    def _args(self, separator: str, rules_separator: str, fa: tuple[str, str]) -> list[str]:
        options: list[tuple[str, str | None]] = [
            ("-dev", separator.join(self.devices) if self.devices else None),
            ("-ngl", None if self.n_gpu_layers is None else str(self.n_gpu_layers)),
            ("-sm", self.split_mode),
            ("-mg", None if self.main_gpu is None else str(self.main_gpu)),
            (
                "-ts",
                separator.join(map(_number, self.tensor_split)) if self.tensor_split else None,
            ),
            ("-ot", rules_separator.join(self.override_tensor) or None),
            ("-ncmoe", None if self.n_cpu_moe is None else str(self.n_cpu_moe)),
            ("-t", None if self.threads is None else str(self.threads)),
            ("-fa", None if self.flash_attn is None else fa[0] if self.flash_attn else fa[1]),
            ("-b", None if self.batch_size is None else str(self.batch_size)),
            ("-ub", None if self.ubatch_size is None else str(self.ubatch_size)),
            ("--rpc", ",".join(self.rpc) or None),
        ]
        return [item for flag, value in options if value is not None for item in (flag, value)]

    def bench_args(self) -> list[str]:
        """Options in ``llama-bench`` syntax (``/`` between values, ``;`` between rules)."""
        return self._args("/", ";", ("1", "0"))

    def common_args(self) -> list[str]:
        """Options in the syntax of ``llama-perplexity``, ``llama-server`` and ``llama-cli``."""
        return self._args(",", ",", ("on", "off"))

    def to_dict(self) -> dict[str, Any]:
        """Return the non-default fields, for result records and sweep files."""
        defaults = Placement()
        return {
            key: list(value) if isinstance(value, tuple) else value
            for key, value in asdict(self).items()
            if value != getattr(defaults, key) or key == "n_gpu_layers"
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Placement:
        """Build a placement from :meth:`to_dict` output or a sweep file table."""
        values = dict(data)
        for key in ("devices", "tensor_split", "override_tensor", "rpc"):
            if values.get(key) is not None:
                values[key] = tuple(values[key])
        unknown = set(values) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown placement option(s): {', '.join(sorted(unknown))}")
        return cls(**values)


# ---------------------------------------------------------------------------
# Output parsing
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class BenchRow:
    """One ``llama-bench`` test: prompt processing (pp) or token generation (tg)."""

    test: str
    tokens_per_second: float
    stddev: float
    model_file: str
    n_prompt: int
    n_gen: int
    build: str


def _test_name(n_prompt: int, n_gen: int) -> str:
    parts = ([f"pp{n_prompt}"] if n_prompt else []) + ([f"tg{n_gen}"] if n_gen else [])
    return "+".join(parts) or "empty"


def parse_bench_jsonl(output: str) -> list[BenchRow]:
    """Parse ``llama-bench -o jsonl`` output.

    Only the model's file name is kept: its directory would reveal the user's home.
    """
    rows = []
    for line in output.splitlines():
        if not line.strip().startswith("{"):
            continue
        data = json.loads(line)
        n_prompt, n_gen = int(data.get("n_prompt", 0)), int(data.get("n_gen", 0))
        rows.append(
            BenchRow(
                test=_test_name(n_prompt, n_gen),
                tokens_per_second=float(data["avg_ts"]),
                stddev=float(data.get("stddev_ts", 0.0)),
                model_file=re.split(r"[\\/]", str(data.get("model_filename", "")))[-1],
                n_prompt=n_prompt,
                n_gen=n_gen,
                build=_build_tag(data.get("build_number")),
            )
        )
    return rows


@dataclass(frozen=True)
class PerplexityResult:
    """What ``llama-perplexity`` reports, with or without KL-divergence."""

    ppl: float
    ppl_error: float | None = None
    ppl_base: float | None = None
    kld: float | None = None
    kld_error: float | None = None
    kld_max: float | None = None
    same_top_p: float | None = None


def _search(pattern: str, text: str) -> re.Match[str] | None:
    return re.search(pattern, text, re.MULTILINE)


def _float(match: re.Match[str] | None, group: int = 1) -> float | None:
    return float(match.group(group)) if match else None


def parse_perplexity(output: str) -> PerplexityResult:
    """Parse ``llama-perplexity`` output (plain run or ``--kl-divergence`` run).

    Raises:
        EngineError: When no perplexity value is found.
    """
    final = _search(rf"Final estimate: PPL = {_NUMBER}{_PLUS_MINUS}{_NUMBER}", output)
    mean_q = _search(rf"Mean PPL\(Q\)\s*:\s*{_NUMBER}{_PLUS_MINUS}{_NUMBER}", output)
    main = final or mean_q
    if main is None:
        raise EngineError("No perplexity value found in llama-perplexity output")
    kld = _search(rf"Mean\s+KLD:\s*{_NUMBER}{_PLUS_MINUS}{_NUMBER}", output)
    return PerplexityResult(
        ppl=float(main.group(1)),
        ppl_error=float(main.group(2)),
        ppl_base=_float(_search(rf"Mean PPL\(base\)\s*:\s*{_NUMBER}", output)),
        kld=_float(kld),
        kld_error=_float(kld, 2),
        kld_max=_float(_search(rf"Maximum KLD:\s*{_NUMBER}", output)),
        same_top_p=_float(_search(rf"Same top p:\s*{_NUMBER}", output)),
    )


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------
class LlamaCppEngine:
    """One installed llama.cpp backend build (``engines/<name>/``).

    Args:
        name: Backend name from ``engines.toml`` (``cuda``, ``vulkan``...).
        directory: Installation directory; tools may sit in nested ``build/bin`` folders.
        runner: Runs the tools.
        release: The release tag recorded when the build was installed, if known; it names
            builds that cannot name themselves.
    """

    def __init__(
        self, name: str, directory: Path, runner: CommandRunner, release: str | None = None
    ) -> None:
        """Store the engine location."""
        self.name = name
        self.directory = directory
        self._runner = runner
        self._release = release

    def tool(self, tool: str) -> Path:
        """Return the path of a llama.cpp tool such as ``llama-bench``.

        Raises:
            EngineError: When the tool is not installed.
        """
        if self.directory.is_dir():
            found = [
                path
                for path in self.directory.rglob(f"{tool}*")
                if path.is_file() and path.name in {tool, f"{tool}.exe"}
            ]
            if found:
                return min(found, key=lambda path: len(path.parts))
        raise EngineError(
            f"{tool} not found for engine '{self.name}'. "
            f"Run: edge-smith engines install {self.name}"
        )

    def _run(self, tool: str, args: list[str], timeout: float | None) -> str:
        result = self._runner.run([str(self.tool(tool)), *args], timeout=timeout).check()
        return f"{result.stdout}\n{result.stderr}"

    def list_devices(self) -> list[Device]:
        """Return the devices this build can use."""
        return parse_devices(self._run("llama-cli", ["--list-devices"], timeout=120))

    def version(self) -> str:
        """Return the build tag, e.g. ``b6990``."""
        return parse_version(self._run("llama-cli", ["--version"], timeout=60))

    def identify(self) -> EngineVersion:
        """Return the build tag and where it comes from.

        The build's own answer comes first; a build that cannot name itself is named by the
        release recorded at install time; otherwise the version is ``unknown``.
        """
        try:
            version = self.version()
        except EdgeSmithError:  # tool missing, failing or printing something unexpected
            version = UNKNOWN
        if version != UNKNOWN:
            return EngineVersion(version, "build")
        if self._release:
            return EngineVersion(self._release, "install-manifest")
        return EngineVersion(UNKNOWN, UNKNOWN)

    def version_or_unknown(self) -> str:
        """Return the build tag: the build's own, else the installed release, else ``unknown``."""
        return self.identify().tag

    def bench(
        self,
        model: Path,
        placement: Placement,
        prompt: int = 512,
        generate: int = 128,
        reps: int = 5,
        timeout: float | None = 3600,
    ) -> list[BenchRow]:
        """Measure prompt-processing and generation speed with ``llama-bench``."""
        args = ["-m", str(model), "-p", str(prompt), "-n", str(generate), "-r", str(reps)]
        output = self._run("llama-bench", [*args, "-o", "jsonl", *placement.bench_args()], timeout)
        rows = parse_bench_jsonl(output)
        if not rows:
            raise EngineError("llama-bench produced no result")
        return rows

    def perplexity(
        self,
        model: Path,
        placement: Placement,
        *,
        text_file: Path | None = None,
        kld_base: Path | None = None,
        compute_kld: bool = False,
        context: int = 512,
        chunks: int | None = None,
        timeout: float | None = 4 * 3600,
    ) -> PerplexityResult:
        """Run ``llama-perplexity``.

        Three modes, as in llama.cpp:

        * ``text_file`` only: plain perplexity on the text;
        * ``text_file`` and ``kld_base``: also save the reference logits to ``kld_base``;
        * ``kld_base`` and ``compute_kld``: compare the model to the saved reference.
        """
        args = ["-m", str(model), "-c", str(context)]
        if text_file is not None:
            args += ["-f", str(text_file)]
        if kld_base is not None:
            args += ["--kl-divergence-base", str(kld_base)]
        if compute_kld:
            args.append("--kl-divergence")
        if chunks is not None:
            args += ["--chunks", str(chunks)]
        output = self._run("llama-perplexity", [*args, *placement.common_args()], timeout)
        return parse_perplexity(output)
