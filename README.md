# edge-smith

*[Version française](README.fr.md)*

A reproducible, security-first benchmark lab for small language models (SLMs) running
entirely on your own hardware: CPU, discrete GPU and integrated GPU, alone or combined.

edge-smith answers practical questions before you build an on-device AI application: which
model and which quantization keep enough quality, how fast they run on each device, and
whether splitting a model between the discrete GPU, the iGPU and the CPU pays off. It
measures with llama.cpp's own tools, keeps the results free of anything that identifies
your machine, and aggregates results from several devices.

## Features

- **Verified engines**: official llama.cpp builds (CPU, CUDA, Vulkan, SYCL...) installed
  only after their SHA-256 digest matches the one GitHub publishes.
- **Speed and fidelity**: `llama-bench` throughput and peak memory; perplexity and
  KL-divergence against a Q8_0 reference with `llama-perplexity`.
- **Placement sweeps**: declarative TOML files that explore GPU x iGPU x CPU splits, layer
  offload, tensor overrides and RPC.
- **Trade-off report**: Markdown report with the Pareto front of speed versus fidelity, per
  machine.
- **Security**: trusted model publishers, GGUF only, fingerprint lock, loopback-only servers,
  firewall rules, read-only audit.
- **Privacy**: random machine alias, redaction, private inventory, commit guard.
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
| [Upgrades](docs/en/UPGRADES.md) | what needs more hardware, and which |
| [Contributing](CONTRIBUTING.md) | how to propose a change |

## Status

Phase 1 (native core) is implemented and tested without hardware; its first run on a real
GPU machine is the next step. Phases 2 to 4 (MLflow view, containerised quality evaluators,
coding assistant and other devices) are planned in `.github/project/backlog.toml`.

## License

Apache-2.0 (see `pyproject.toml`).
