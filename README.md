# edge-smith

*[Version française](README.fr.md)*

<!-- Badges: uncomment once the repository is public (see "Going public" in DEVELOPMENT).
[![CI](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml/badge.svg)](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml)
![License](https://img.shields.io/github/license/willproof-labs/edge-smith)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
-->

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
  stay on the machine until you publish them to a separate archive.
- **Automation**: GitHub Actions CI/CD, Ansible provisioning and result collection, a
  versioned GitHub project backlog.

## Quick start

```powershell
git clone https://github.com/YOUR-ACCOUNT/edge-smith.git
cd edge-smith
poetry lock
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
| [Results archive](docs/en/ARCHIVE.md) | where results are published, and their format |
| [Upgrades](docs/en/UPGRADES.md) | what needs more hardware, and which |
| [Contributing](CONTRIBUTING.md) | how to propose a change |

## Status

Phase 1 (native core) is implemented and tested without hardware; its first run on a real
GPU machine is the next step. Phase 2 has started with the local program engine; task
evaluation suites and energy per batch come next. Phases 3 to 5 (MLflow view, containerised
quality evaluators, coding assistant and other devices) follow, on the project board.

## License

Apache-2.0 (see `pyproject.toml`).
