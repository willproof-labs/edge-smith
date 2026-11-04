"""The ``edge-smith`` command line: argument parsing only.

The work is done by :mod:`edge_smith.app`.

Expected problems (missing model, failed download, privacy violation...) end with a
one-line ``error:`` message and exit code 2; a real bug keeps its traceback.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from edge_smith import __version__
from edge_smith.app import EdgeSmith, Output
from edge_smith.engines.llama_cpp import SPLIT_MODES, Placement
from edge_smith.errors import EdgeSmithError

Handler = Callable[[EdgeSmith, argparse.Namespace], int]


def _csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _floats(value: str) -> tuple[float, ...]:
    try:
        return tuple(float(item) for item in _csv(value))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected numbers like 3,1 - got {value!r}") from None


def _on_off(value: str) -> bool:
    if value not in {"on", "off"}:
        raise argparse.ArgumentTypeError("expected on or off")
    return value == "on"


# ---------------------------------------------------------------------------
# Placement options, shared by every benchmark command
# ---------------------------------------------------------------------------
def add_placement_options(parser: argparse.ArgumentParser) -> None:
    """Add the options that describe how a model is spread over devices."""
    group = parser.add_argument_group("placement (see 'edge-smith engines devices <engine>')")
    group.add_argument("--engine", help="engine to use (default: first installed)")
    group.add_argument("--devices", type=_csv, help="devices, e.g. CUDA0,Vulkan0 or none")
    group.add_argument("--ngl", type=int, default=99, help="layers on the GPUs (default 99)")
    group.add_argument("--split-mode", choices=sorted(SPLIT_MODES))
    group.add_argument("--main-gpu", type=int)
    group.add_argument("--tensor-split", type=_floats, help="share per device, e.g. 3,1")
    group.add_argument(
        "--override-tensor",
        action="append",
        default=[],
        help="tensor rule such as 'ffn_.*=CPU' (repeatable)",
    )
    group.add_argument("--n-cpu-moe", type=int, help="MoE layers whose experts stay on CPU")
    group.add_argument("--threads", type=int)
    group.add_argument("--flash-attn", type=_on_off, metavar="on|off")
    group.add_argument("--rpc", type=_csv, default=(), help="host:port of rpc-server(s)")
    group.add_argument("--cpu-only", action="store_true", help="run everything on the CPU")


def placement_from_args(args: argparse.Namespace) -> Placement:
    """Build a :class:`Placement` from parsed placement options."""
    if args.cpu_only:
        return Placement.cpu_only(threads=args.threads)
    return Placement(
        devices=args.devices,
        n_gpu_layers=args.ngl,
        split_mode=args.split_mode,
        main_gpu=args.main_gpu,
        tensor_split=args.tensor_split,
        override_tensor=tuple(args.override_tensor),
        n_cpu_moe=args.n_cpu_moe,
        threads=args.threads,
        flash_attn=args.flash_attn,
        rpc=tuple(args.rpc),
    )


# ---------------------------------------------------------------------------
# Command tree
# ---------------------------------------------------------------------------
def _command(
    subparsers: Any, name: str, help_text: str, handler: Handler
) -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = subparsers.add_parser(name, help=help_text)
    parser.set_defaults(handler=handler)
    return parser


def _add_engine_commands(subparsers: Any) -> None:
    engines = subparsers.add_parser("engines", help="llama.cpp builds").add_subparsers(
        required=True
    )
    install = _command(
        engines,
        "install",
        "install verified builds",
        lambda app, a: app.engines_install(a.names, a.force, a.allow_unverified),
    )
    install.add_argument("names", nargs="*", help="engines (default: enabled in engines.toml)")
    install.add_argument("--force", action="store_true", help="reinstall the same release")
    install.add_argument("--allow-unverified", action="store_true", help="accept no digest")
    _command(engines, "list", "show engines and their state", lambda app, a: app.engines_list())
    devices = _command(
        engines, "devices", "devices an engine sees", lambda app, a: app.engines_devices(a.name)
    )
    devices.add_argument("name")


def _add_model_commands(subparsers: Any) -> None:
    models = subparsers.add_parser("models", help="GGUF models").add_subparsers(required=True)
    download = _command(
        models,
        "download",
        "download from Hugging Face",
        lambda app, a: app.models_download(a.names, a.allow_untrusted),
    )
    download.add_argument("names", nargs="*", help="models (default: enabled in models.toml)")
    download.add_argument("--allow-untrusted", action="store_true")
    _command(models, "verify", "re-hash every model file", lambda app, a: app.models_verify())
    _command(models, "list", "list downloaded models", lambda app, a: app.models_list())
    datasets = subparsers.add_parser("datasets", help="evaluation data").add_subparsers(
        required=True
    )
    _command(datasets, "prepare", "download WikiText-2", lambda app, a: app.datasets_prepare())


def _add_bench_commands(subparsers: Any) -> None:
    bench = subparsers.add_parser("bench", help="run one benchmark").add_subparsers(required=True)
    speed = _command(
        bench,
        "speed",
        "throughput and peak memory (llama-bench)",
        lambda app, a: app.bench_speed(
            a.model, a.engine, placement_from_args(a), a.prompt, a.generate, a.reps
        ),
    )
    speed.add_argument("model", help="reference such as gemma4-e2b:Q4_K_M")
    speed.add_argument("-p", "--prompt", type=int, default=512, help="prompt tokens")
    speed.add_argument("-n", "--generate", type=int, default=128, help="generated tokens")
    speed.add_argument("-r", "--reps", type=int, default=5, help="repetitions")
    add_placement_options(speed)
    fidelity = _command(
        bench,
        "fidelity",
        "perplexity and KL-divergence (llama-perplexity)",
        lambda app, a: app.bench_fidelity(
            a.model, a.reference, a.engine, placement_from_args(a), a.chunks
        ),
    )
    fidelity.add_argument("model")
    fidelity.add_argument("--reference", required=True, help="e.g. gemma4-e2b:Q8_0")
    fidelity.add_argument("--chunks", type=int, default=20, help="512-token chunks (default 20)")
    add_placement_options(fidelity)
    program = _command(
        bench,
        "program",
        "speed and peak memory of a local program",
        lambda app, a: app.bench_program(a.name, a.inputs, a.limit),
    )
    program.add_argument("name", help="program declared in config/programs.toml")
    program.add_argument("--inputs", type=Path, required=True, help="JSON Lines file")
    program.add_argument("--limit", type=int, help="use only the first N inputs")
    sweep = _command(
        subparsers, "sweep", "run a placement sweep", lambda app, a: app.sweep(a.file)
    )
    sweep.add_argument("file", help="name in config/sweeps/ or path to a TOML file")
    _command(subparsers, "report", "write results/REPORT.md", lambda app, a: app.report())
    results = subparsers.add_parser("results", help="published results").add_subparsers(
        required=True
    )
    _command(results, "mine", "files measured by this machine", lambda app, a: app.results_mine())
    publish = _command(
        results,
        "publish",
        "copy the results to the archive",
        lambda app, a: app.results_publish(a.dry_run),
    )
    publish.add_argument("--dry-run", action="store_true", help="only count what would be added")
    quick = _command(
        subparsers, "quickstart", "first complete run", lambda app, a: app.quickstart(a.dry_run)
    )
    quick.add_argument("--dry-run", action="store_true", help="only list the steps")


def _add_program_commands(subparsers: Any) -> None:
    programs = subparsers.add_parser("programs", help="local programs").add_subparsers(
        required=True
    )
    _command(programs, "list", "declared programs", lambda app, a: app.programs_list())
    trust = _command(
        programs,
        "trust",
        "accept a program's current files",
        lambda app, a: app.programs_trust(a.name),
    )
    trust.add_argument("name")


def _add_security_commands(subparsers: Any) -> None:
    security = subparsers.add_parser("security", help="audit and hardening").add_subparsers(
        required=True
    )
    audit = _command(
        security, "audit", "read-only checks", lambda app, a: app.security_audit(a.deep)
    )
    audit.add_argument("--deep", action="store_true", help="also re-hash every model")
    firewall = _command(
        security,
        "harden-firewall",
        "block engines in the firewall (administrator)",
        lambda app, a: app.harden_firewall(a.remove),
    )
    firewall.add_argument("--remove", action="store_true")
    _command(security, "install-hook", "install the git hooks", lambda app, a: app.install_hook())
    guard = _command(
        subparsers,
        "guard",
        "check files for private information",
        lambda app, a: app.run_guard(a.all),
    )
    scope = guard.add_mutually_exclusive_group()
    scope.add_argument("--staged", action="store_true", help="staged files (default)")
    scope.add_argument("--all", action="store_true", help="every tracked file")


def build_parser() -> argparse.ArgumentParser:
    """Return the complete argument parser."""
    parser = argparse.ArgumentParser(
        prog="edge-smith",
        description="Benchmark small language models on your own CPU, GPU and iGPU.",
    )
    parser.add_argument("--version", action="version", version=f"edge-smith {__version__}")
    subparsers = parser.add_subparsers(required=True, metavar="command")
    _command(subparsers, "init", "first-time set-up (alias, key, hook)", lambda app, a: app.init())
    _command(subparsers, "hardware", "inventory this machine", lambda app, a: app.hardware())
    _add_engine_commands(subparsers)
    _add_model_commands(subparsers)
    _add_bench_commands(subparsers)
    _add_program_commands(subparsers)
    _add_security_commands(subparsers)
    return parser


def main(
    argv: Sequence[str] | None = None,
    app_factory: Callable[[], EdgeSmith] = EdgeSmith.from_environment,
    out: Output = print,
) -> int:
    """Run the command line and return the exit code."""
    args = build_parser().parse_args(argv)
    try:
        handler: Handler = args.handler
        return handler(app_factory(), args)
    except EdgeSmithError as error:
        out(f"error: {error}")
        return 2
    except KeyboardInterrupt:
        out("interrupted")
        return 130
