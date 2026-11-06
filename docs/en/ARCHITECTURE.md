# Architecture

*[Version française](../fr/ARCHITECTURE.md)*

## Principles

1. **Reuse before building.** Measurements come from llama.cpp's own tools, quality
   evaluations from established harnesses. edge-smith builds only what does not exist: the
   orchestration, the GPU x iGPU x CPU placement sweeps, the security and privacy layer, and
   the aggregation of results from several devices.
2. **One responsibility per module and per class.** Parsing, running, measuring, storing and
   reporting are separate, so each can be tested and replaced alone.
3. **Everything that touches the outside world is injected**: commands, operating system,
   Hugging Face, GitHub, clock. The whole application runs in tests without a GPU or a
   network.
4. **Secure and private by default.** Verified downloads, loopback-only servers, a random
   machine alias, redaction before anything is written to `results/`.
5. **Test first.** Every behaviour starts as a failing test ([DEVELOPMENT.md](DEVELOPMENT.md)).

## What edge-smith builds and what it reuses

| Need | Reused | Built by edge-smith |
|---|---|---|
| Speed | `llama-bench` | placement description, peak memory probe, records |
| Fidelity | `llama-perplexity` (perplexity, KL-divergence) | reference cache, records |
| Devices and backends | official llama.cpp builds | verified installer, device listing |
| Downloads | `huggingface_hub` | trusted publishers, GGUF only, fingerprint lock |
| Placement experiments | llama.cpp options (`-dev`, `-ts`, `-ot`, `--rpc`...) | declarative TOML sweeps |
| Local programs (phase 2) | the program's own code | line protocol, Python host, per-process memory, fingerprints |
| Quality evaluations (phase 4) | lm-evaluation-harness, EvalPlus, BFCL via EvalScope | sandboxed containers, redaction |
| Browsing results (phase 3) | MLflow | read-only export |
| Provisioning | Ansible, GitHub Actions | roles, playbooks, workflows |

## Module map

```text
src/edge_smith/
  cli.py  app.py  paths.py  config.py  errors.py  integrity.py  process.py
  platforms/  base.py  windows.py  linux.py  macos.py
  hardware/   facts.py  nvidia.py  inventory.py
  engines/    release.py  archive.py  installer.py  llama_cpp.py  server.py
  models/     registry.py  lockfile.py  downloader.py
  benchmarks/ datasets.py  memory.py  speed.py  fidelity.py  placement.py  pareto.py
  results/    record.py  store.py  privacy.py  archive.py
  programs/   spec.py  session.py  host.py  lock.py  bench.py
  security/   audit.py  commit_guard.py  hooks.py
  report/     markdown.py
```

| Module | Responsibility |
|---|---|
| `cli` | parse arguments, print one-line errors; no logic |
| `app` | composition root: builds the objects and implements each command |
| `paths`, `config` | where files are; TOML files turned into validated dataclasses |
| `process` | run programs without a shell; the seam that tests replace |
| `platforms` | what differs between Windows, Linux and macOS (permissions, firewall, hardware) |
| `hardware` | private inventory and public summary |
| `engines` | install verified llama.cpp builds; command lines and output parsing |
| `models` | resolve `name:QUANT`, fingerprint files, download from trusted publishers |
| `benchmarks` | speed, fidelity, sweeps, Pareto fronts |
| `results` | records, JSON Lines storage, redaction, copy to the archive |
| `programs` | local programs: declaration, line protocol, standalone Python host, fingerprints, speed and memory |
| `security` | read-only audit, commit guard |
| `report` | Markdown report from the result files |

## Data flow

```mermaid
flowchart LR
  config[config/*.toml] --> app
  app --> engines[llama.cpp tools]
  engines --> parsers[parsers]
  parsers --> records[RunRecord]
  records --> redactor[Redactor]
  redactor --> store[results/kind/alias.jsonl]
  store --> report[results/REPORT.md]
  store --> archive[archive, results archive]
  store --> mlflow[MLflow view, phase 3]
```

## Native core and containers

The core runs **natively**: placement experiments need every device, and on Windows a
container cannot reach the Intel integrated GPU. Containers are kept for what does not
depend on the device and benefits from isolation (phase 4): quality evaluators, a CUDA
llama-server for them, and the MLflow view. They run on an internal network, the MLflow view
is bound to 127.0.0.1, and no container receives the Docker socket.

## Result files

`results/<kind>/<alias>.jsonl` holds one JSON record per line: kind, machine alias, day,
model, engine and version, placement, metrics, notes. One file per machine and per kind means
that results measured on a laptop, a phone and a desktop are gathered without conflicts and
aggregated just by reading every file. The files are the source of truth; `REPORT.md` and
the MLflow view are rebuilt from them. They stay on the machine until
`edge-smith results archive` copies them to the archive ([ARCHIVE.md](ARCHIVE.md)).

## Decision log

### D1. Pure Python instead of PowerShell scripts

The prototype was a set of PowerShell scripts. Python runs the same code on Windows, Linux,
macOS and Android (Termux), can be unit-tested and typed, and keeps one implementation.

### D2. Poetry 2 rather than uv

uv is fast but still at version 0.x; Poetry 2 is mature, follows the standard
`[project]` table and its lock file pins hashes. The maintainers already know it.

### D3. Measure with llama.cpp's own tools

`llama-bench` and `llama-perplexity` are what the llama.cpp community uses and publishes;
reusing them keeps numbers comparable and avoids measurement bugs of our own.

### D4. Native core, containers only for isolation

See "Native core and containers" above.

### D5. MLflow as a read-only view

The versioned JSON Lines files stay the source of truth; MLflow is an export that can be
deleted and rebuilt at any time, never a database to back up.

### D6. No Portainer

Portainer needs the Docker socket, which is equivalent to root access on the host.
`docker compose` profiles are enough for a handful of on-demand containers.

### D7. TOML configuration validated at load time

TOML is in the standard library and readable. Every file becomes a frozen dataclass and
every error names the file and the field, before any benchmark starts.

### D8. KL-divergence against Q8_0 as the main fidelity measure

KL-divergence detects differences that perplexity hides. Reference logits are large, so
runs default to 20 chunks of 512 tokens.

### D9. One placement description, two syntaxes

`llama-bench` writes `CUDA0/Vulkan0` and `3/1` where the other tools write `CUDA0,Vulkan0`
and `3,1`. A single `Placement` dataclass renders both, so sweeps and records never depend
on the tool.

### D10. Trust on first use for models

Hugging Face does not sign files. The first download records each file's SHA-256 with the
repository commit; any later change is detected and refused.

### D11. First-party GitHub Actions only

Workflows use only `actions/*` actions; other tools come from PyPI (pinned by
`poetry.lock`) or from a container image pinned by digest. Actions are pinned by full commit
SHA, with their version in a comment that Dependabot updates: a tag can be moved to other
code, a SHA cannot.

### D12. SYCL fp32 build on Linux

The fp16 build is faster but computes in half precision. edge-smith favours quality: the
fp32 build is the default and fp16 can be measured as a separate engine.

### D13. Ansible for several machines, results collected per alias

Ansible needs no agent on the machines. Each machine lists its own result files
(`edge-smith results mine`), so a stale copy of another machine's results is never collected
over a fresher one.

### D14. Organization conventions, shared rather than copied

Issue forms, the pull request checklist, commit rules and the secret scan come from the
`willproof-labs/.github` repository, so every product follows the same way of working.
Its reusable workflows are the only exception to D11: they belong to the organization and
use only first-party actions themselves. They are called by the commit SHA of a version tag
of that repository (`v1.0.0`), never by branch, so that Dependabot proposes each new version. The commit checker is the one file copied, because
the local git hook must work offline.

### D15. Local programs speak one JSON line per input

Any program can be measured if it reads one JSON value per line and answers with one per
line: no plug-in API, no dependency on edge-smith, any language. The program stays running
for the whole batch, so start-up is paid once and reported apart from the steady state.
A Python function is served by a standalone, standard-library-only host script in its own
process: memory is measured per process tree, a crash never stops edge-smith, and the
function may live in another virtual environment. Program files are fingerprinted on first
use, like models (D10); the lock stays in `private/` because it names local paths.

### D16. Measure locally, archive deliberately

Results were first versioned with the code, so that several machines could share them. But
the repository belongs to a named person: an alias hides the machine, not its owner, and a
public history would expose every measurement and driver change. Results now stay in
`results/`, which git ignores; `edge-smith results archive` copies what deserves to be kept to
a separate archive, after a privacy check. The archive location is a relative default in
`config/results.toml`, overridden per machine by `EDGE_SMITH_RESULTS_ARCHIVE`, and the
archive carries a format version: it is the contract with other tools that analyse results.
Archiving is not publishing: sharing a selection of results with others is a separate step.
