# edge-smith

*[Version française](README.fr.md)*

[![CI](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml/badge.svg)](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml)
![License](https://img.shields.io/github/license/willproof-labs/edge-smith)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)

**Find the best small AI model your devices can really run: measured on your own hardware,
not guessed.**

## Why edge-smith

An AI application that runs 100 % on the device has to pick a model, a quantization and a
way to spread the work over the CPU, the discrete GPU and the integrated GPU. Every choice
trades quality for speed and memory, and the right answer depends on the machine.

- **For** developers of on-device AI applications for PCs, Macs, phones and tablets.
- **The problem**: published benchmarks come from other machines, and rarely say how much
  quality a smaller model or a quantization actually costs.
- **The answer**: edge-smith measures speed, memory and fidelity on your own devices,
  explores how to split a model across them, and shows the best trade-offs on a Pareto front.
- **The difference**: results are reproducible (verified engines, fingerprinted models,
  versioned configurations), the lab is secure by default, and machines stay anonymous, so
  results from several devices can be shared and compared.

Language models are measured today through llama.cpp; other model families (speech,
vision) are meant to plug in as new engines.

## Why "smith"

A *smith* is a craftsman who works metal. Here, it is closer to a mechanic.

A long time ago, one of my managers told me: "You don't work like a researcher or an
engineer, but like a mechanic: it is when your hands are in the engine that you understand
how it works, not by reading reviews or the manual." I made this philosophy part of my work:
always check, always test, always challenge, on my own data, in my own context. Yes, it
takes longer. Yes, it has been done before. But it has always given me real skill, and a
critical eye that shapes my whole career.

edge-smith is me, wary of blind trust in large models. edge-smith is me, wanting to get my
hands in, and to know how LLMs really work and what they are really good for. edge-smith is
me, without the means to buy overpriced machines or pay for subscriptions I am not sure will
pay off. edge-smith is me, wanting to give informed advice, not just a "trust me, bro".
edge-smith is me, finding out how far one can go with duct tape and a shoestring, without
compromising my security, my privacy or my credibility.

## Features

- **Verified engines**: official llama.cpp builds (CPU, CUDA, Vulkan, SYCL...) installed
  only after their SHA-256 digest matches the one GitHub publishes.
- **Speed and fidelity**: `llama-bench` throughput and peak memory; perplexity and
  KL-divergence against a Q8_0 reference with `llama-perplexity`.
- **Placement sweeps**: declarative TOML files that explore GPU x iGPU x CPU splits, layer
  offload, tensor overrides and RPC.
- **Local programs**: measure any executable or Python function (a rule-based engine, a
  spaCy pipeline...) on a batch of inputs: first answer, p50 / p95 latency, throughput and
  per-process peak memory.
- **Trade-off report**: Markdown report with the Pareto front of speed versus fidelity, per
  machine.
- **Security**: trusted model publishers, GGUF only, fingerprint lock, loopback-only servers,
  firewall rules, read-only audit.
- **Privacy**: random machine alias, redaction, private inventory, commit guard; results
  stay on the machine until you archive them separately.
- **Automation**: GitHub Actions CI/CD, Ansible provisioning and result collection, a
  GitHub project board whose issues are the backlog.

## Quick start

You need Python 3.11 to 3.13, [Poetry](https://python-poetry.org/) 2 and git, on Windows,
Linux or macOS ([Guide, section 1](docs/en/GUIDE.md#1-what-you-need)). edge-smith is not on
PyPI: install it from this repository, or from the files of a
[verifiable release](https://github.com/willproof-labs/edge-smith/releases).

```powershell
git clone https://github.com/willproof-labs/edge-smith.git
cd edge-smith
poetry install
poetry run edge-smith init
poetry run edge-smith quickstart
```

## Documentation

| Page | Content |
|---|---|
| [Guide](docs/en/GUIDE.md) | step by step, every command |
| [Architecture](docs/en/ARCHITECTURE.md) | modules, data flow, decision log |
| [Security](docs/en/SECURITY.md) | threats, controls, privacy, the audit |
| [Development](docs/en/DEVELOPMENT.md) | TDD, quality gate, CI/CD, GitHub project |
| [Deployment](docs/en/DEPLOYMENT.md) | Ansible on several machines |
| [Results archive](docs/en/ARCHIVE.md) | where results are archived, and their format |
| [Upgrades](docs/en/UPGRADES.md) | what needs more hardware, and which |
| [Contributing](CONTRIBUTING.md) | how to propose a change |

## Status and roadmap

**v0.1.0**, the first public release, [published](https://github.com/willproof-labs/edge-smith/releases/tag/v0.1.0) on 22 December 2026
([#15](https://github.com/willproof-labs/edge-smith/issues/15)): the native core, measured on a real laptop with a CPU,
an NVIDIA GPU and an Intel integrated GPU. Each file of the release carries a signed build
provenance attestation: `gh attestation verify <file> --repo willproof-labs/edge-smith`
checks that this repository's release workflow built it.

- Verified llama.cpp engines and fingerprinted models, pinned to exact versions.
- Speed and peak memory (system-wide, and per process where the driver reports it),
  fidelity against a Q8_0 reference, placement sweeps and the trade-off report.
- Local programs, measured like engines.
- A separate results archive, in a documented format.
- Security and privacy controls, with a read-only audit.

**v0.2.0** ([#51](https://github.com/willproof-labs/edge-smith/issues/51)): choosing a model for local coding work.

- First, llama.cpp b13549 measured against b11960, before the pinned build moves
  ([#76](https://github.com/willproof-labs/edge-smith/issues/76)).
- Gemma 4 QAT and small coding models in the catalog ([#48](https://github.com/willproof-labs/edge-smith/issues/48)).
- HumanEval+ in an isolated sandbox, with no network and no fallback to the host
  ([#19](https://github.com/willproof-labs/edge-smith/issues/19)).
- Per-process GPU memory on Windows, and the memory an integrated GPU borrows from the RAM
  ([#50](https://github.com/willproof-labs/edge-smith/issues/50)).

**v0.3.0** ([milestone](https://github.com/willproof-labs/edge-smith/milestone/7)): task quality and repeatable campaigns.

- Task evaluation suites with a quality floor, starting with sentiment analysis
  ([#28](https://github.com/willproof-labs/edge-smith/issues/28)).
- A time-boxed spike to choose how test campaigns are kept and rerun: MLflow or a lighter
  tool ([#77](https://github.com/willproof-labs/edge-smith/issues/77)).
- Records marked as excluded, with their reason, kept out of the conclusions
  ([#78](https://github.com/willproof-labs/edge-smith/issues/78)).
- Energy per batch ([#29](https://github.com/willproof-labs/edge-smith/issues/29)) and fidelity on a French corpus
  ([#31](https://github.com/willproof-labs/edge-smith/issues/31)).

**Later** ([milestone](https://github.com/willproof-labs/edge-smith/milestone/8)): more quality evaluators in containers, a local
coding assistant, and other devices: Mac, Android, iPhone. Each release has its own
[milestone](https://github.com/willproof-labs/edge-smith/milestones).

## License

Apache-2.0: see [LICENSE](LICENSE).
