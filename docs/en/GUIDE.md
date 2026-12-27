# edge-smith guide

*[Version française](../fr/GUIDE.md)*

This guide takes you from an empty machine to a report that compares the speed and the
fidelity of small language models on your CPU, discrete GPU and integrated GPU. Every
command runs from the root of the repository. Nothing leaves your machine except the
downloads of llama.cpp and of the models, both verified.

## 1. What you need

- Windows 10/11, Linux (or WSL) or macOS.
- Python 3.11 to 3.13 (3.12 recommended), [Poetry](https://python-poetry.org/) 2.x and git.
- Up-to-date GPU drivers. NVIDIA: the driver alone is enough, llama.cpp ships its CUDA
  runtime. Intel and AMD: the vendor's graphics driver (it provides Vulkan).
- About 30 GB of free disk space to start, 80 GB to be comfortable (section 15).

## 2. Install

```powershell
git clone https://github.com/willproof-labs/edge-smith.git
cd edge-smith
poetry install
poetry run edge-smith --version
```

`poetry.lock` is versioned, so every machine and CI install exactly the same versions.

## 3. First-time set-up

```powershell
poetry run edge-smith init
```

`edge-smith init` does four things:

1. creates a random **machine alias** (`private/machine.toml`), published instead of the
   machine's real name; you may rename it, for example `lab-laptop`;
2. creates an **API key** for local servers (`private/api.key`), readable by you only;
3. installs the **commit guard**, a git hook that refuses any commit containing private
   information (machine name, user name, paths, serial numbers...);
4. runs `edge-smith hardware`: the complete inventory goes to `private/hardware-full.json`
   (never versioned), a summary limited by `config/privacy.toml` goes to
   `results/hardware/<alias>.json`.

Run `edge-smith hardware` again after changing a component or a driver.

## 4. Engines

An engine is an official llama.cpp build for one backend. Each one sees different devices:

| Engine | Sees | Typical use |
|---|---|---|
| `cpu` | the processor | baseline, and machines without a usable GPU |
| `cuda` | NVIDIA GPUs | fastest path on an NVIDIA card |
| `vulkan` | every GPU, discrete and integrated, of any vendor | combining a discrete GPU and an iGPU |
| `sycl` | Intel GPUs | the Intel iGPU with Intel's own stack |
| `openvino`, `rocm` | Intel GPU/NPU, AMD GPUs | disabled by default |

```powershell
poetry run edge-smith engines list
poetry run edge-smith engines install
poetry run edge-smith engines devices vulkan
```

`engines install` downloads the builds listed in `config/engines.toml` for your system,
checks each archive against the SHA-256 digest published by GitHub, and installs it only if
everything matches. `engines devices` prints the names llama.cpp gives to your devices
(`CUDA0`, `Vulkan0`, `Vulkan1`...): you will use them to place models. The numbering
depends on the machine: the discrete GPU is not always number 0. On a laptop with an Intel
integrated GPU and an NVIDIA GPU, Vulkan may list the integrated GPU first (`Vulkan0`) and
the NVIDIA GPU second (`Vulkan1`), while CUDA calls the NVIDIA GPU `CUDA0`: check before
placing, and confirm with a short speed run on each device.

The `tag` of `engines.toml` pins one llama.cpp build (for example `b11960`), so every
measurement of a series uses the same engines. Change it on purpose, then run
`edge-smith engines install --force`; `security audit` reports a floating `latest`.

On Windows, then block the engines in the firewall, from an **administrator** terminal:

```powershell
poetry run edge-smith security harden-firewall
```

## 5. Models and data

```powershell
poetry run edge-smith models download gemma4-e2b
poetry run edge-smith models list
poetry run edge-smith models verify
poetry run edge-smith datasets prepare
```

Models are listed in `config/models.toml` and referenced as `name:QUANTIZATION`, for
example `gemma4-e2b:Q4_K_M`. Only GGUF files from trusted publishers
(`config/security.toml`) are accepted; each file's fingerprint is recorded in
`config/models.lock.json` and checked before every benchmark. `datasets prepare` downloads
WikiText-2, the text llama.cpp uses for its own perplexity figures.

`models verify` computes every fingerprint again and prints one line per file: `OK` when it is
unchanged, `FAIL` when it was modified or is missing, `WARN` when it has no fingerprint in
`config/models.lock.json`, usually because edge-smith did not download it. The metadata
Hugging Face keeps in `.cache/huggingface/` is not reported.

Each enabled model names its files exactly and pins a `revision`, the Hugging Face commit to
download: a repository can replace its files under the same names. After a first download,
the revision is in the lock file (`"source": "owner/repo@<revision>"`). To compare
quantizations, take the candidates and the Q8_0 reference from the same publisher, so that
fidelity measures the quantization and not two different conversions.

## 6. The quick start

```powershell
poetry run edge-smith quickstart --dry-run
poetry run edge-smith quickstart
```

The quick start chains the previous steps, measures the speed of `gemma4-e2b:Q4_K_M` with
every installed engine, compares its fidelity with `gemma4-e2b:Q8_0`, and writes the report.
If a step fails, fix it and run the command it prints.

## 7. Measuring speed

```powershell
poetry run edge-smith bench speed gemma4-e2b:Q4_K_M --engine cuda
poetry run edge-smith bench speed gemma4-e2b:Q4_K_M --engine vulkan --devices Vulkan0,Vulkan1 --tensor-split 3,1
poetry run edge-smith bench speed gemma4-e2b:Q4_K_M --cpu-only --threads 8
```

`bench speed` runs `llama-bench` and records prompt processing speed (tokens per second
read), generation speed (tokens per second written) and the peak memory used. Placement
options decide where the model runs:

| Option | Meaning |
|---|---|
| `--devices CUDA0,Vulkan0` | devices to use; `none` means CPU only |
| `--ngl 20` | number of layers on the GPUs (default: all) |
| `--tensor-split 3,1` | share of the model per device |
| `--split-mode layer` | split by layers (`layer`), by rows (`row`) or not at all (`none`) |
| `--override-tensor 'ffn_.*=CPU'` | keep some tensors on a given device (repeatable) |
| `--n-cpu-moe 8` | mixture-of-experts layers whose experts stay in system RAM |
| `--threads 8` | CPU threads |
| `--flash-attn on` | flash attention on or off |
| `--rpc 127.0.0.1:50052` | devices exposed by an `rpc-server` |
| `--cpu-only` | everything on the CPU |

A run that fails, for instance because the model does not fit in VRAM, is recorded too:
knowing what does not fit is a result.

## 8. Measuring fidelity

```powershell
poetry run edge-smith bench fidelity gemma4-e2b:Q4_K_M --reference gemma4-e2b:Q8_0
```

Quantization makes a model smaller and faster, and a little different. `bench fidelity`
measures how different, with `llama-perplexity`:

- **PPL** (perplexity): how surprised the model is by WikiText-2; lower is better, but two
  models can have the same perplexity and still answer differently;
- **mean KLD** (KL-divergence): how far, token after token, the probabilities of the model
  are from those of the reference; 0 means identical, and it is the most sensitive measure;
- **same top token**: how often both models would pick the same next token.

The reference logits are computed once per engine, build and placement, and cached in
`datasets/kld/`: a record always compares a candidate and a reference computed the same way.
They are large (about the vocabulary size times 2 bytes per scored token): the default of 20
chunks of 512 tokens keeps them around 3 GB for a 262k-token vocabulary. Raise `--chunks`
for tighter error bars. Files cached before edge-smith tracked the engine (#58) are never
reused: delete them from `datasets/kld/` to free the space.

Fidelity depends little on the device, but engines do not compute exactly the same numbers:
compare fidelity records of the same engine, and measure fidelity with the engine and the
devices whose speed you want to judge. `bench fidelity` takes the same placement options as
`bench speed`, and its records keep them.

## 9. Placement sweeps

```powershell
poetry run edge-smith sweep vulkan-gpu-igpu-cpu
```

A sweep measures many placements in one go. It is a TOML file in `config/sweeps/`; any
option given as a list of values is expanded into one run per value:

```toml
name = "vulkan-gpu-igpu-cpu"
engines = ["vulkan"]
models = ["gemma4-e2b:Q4_K_M"]

[[placements]]
label = "split"
devices = ["Vulkan0", "Vulkan1"]
tensor_split = [[3, 1], [2, 1], [1, 1]]
```

Three sweeps are provided: `vulkan-gpu-igpu-cpu` (discrete GPU, iGPU, CPU and splits),
`cuda-partial-offload` (how many layers must sit on the NVIDIA GPU) and `cuda-rpc-igpu`
(experimental, next section). Adapt the device names to the output of
`edge-smith engines devices`.

### Combining two backends (CUDA and the iGPU)

No official build contains both CUDA and an Intel backend. llama.cpp's RPC backend bridges
them: an `rpc-server` from the Vulkan build exposes the iGPU, and the CUDA build uses it as an
extra device. Start the server on the loopback address only, in a second terminal:

```powershell
engines/vulkan/rpc-server -H 127.0.0.1 -p 50052
poetry run edge-smith sweep cuda-rpc-igpu
```

This path is experimental: check the device list printed by the CUDA build, and keep in
mind that the RPC link adds latency.

## 10. Measuring local programs

```powershell
poetry run edge-smith programs list
poetry run edge-smith bench program word-stats --inputs examples/programs/sentences.jsonl
poetry run edge-smith programs trust word-stats
```

Any local program can be measured like an engine: a rule-based engine, a spaCy pipeline, a
small ONNX classifier... Declare it in `config/programs.toml`, either as an executable or as
a Python function:

```toml
[[programs]]
name = "word-stats"
kind = "python"
target = "word_stats:analyse"
path = "examples/programs"
fingerprint = ["examples/programs/word_stats.py"]
```

The program reads **one JSON value per line** on its standard input and answers with **one
JSON value per line**, flushing each answer. A Python function receives the decoded value
and returns a JSON-serialisable one; edge-smith serves it in a separate process, so a crash
never stops edge-smith and its memory is measured on its own. `python = "..."` runs it with
another interpreter, for instance the program's own virtual environment.

`bench program` sends every line of the inputs file (`--limit N` keeps the first N) and
measures:

- the **first answer**, start-up included (loading a model, a dictionary...);
- the **latency** of the following answers (p50 and p95) and their **throughput**;
- the **peak memory** of the program's own processes, not of the whole system.

The program runs without a shell, with a minimal environment (no tokens or keys) and a
time limit (`startup_timeout_s`, `timeout_s`). The files listed in `fingerprint` are
recorded on first use; if they change, the program is refused until
`edge-smith programs trust <name>` accepts the new version, so results of two versions are
never mixed silently. Keep paths relative in this versioned file: absolute paths can name
you or your machine.

## 11. Reports and results

```powershell
poetry run edge-smith report
poetry run edge-smith results mine
poetry run edge-smith results archive --dry-run
poetry run edge-smith results archive
```

Results are stored in `results/<kind>/<alias>.jsonl`, one line per measurement and one file
per machine. This directory stays on the machine: git ignores it, so you can measure as
often as you like. `edge-smith report` rebuilds `results/REPORT.md`: speed, fidelity, local
programs, and the **speed / fidelity trade-off**, where the rows marked ★ form the Pareto
front of their machine (nothing else is both faster and closer to the reference).
`results mine` lists the files measured by this machine; the Ansible `collect` playbook uses
it ([DEPLOYMENT.md](DEPLOYMENT.md)).

The report shows the latest measurement of each configuration, and the result files keep
them all. It merges two records only when everything below is identical:

- **speed**: machine, model, engine, engine version and the whole placement (devices, layers,
  every other option, sweep label, prompt and generated tokens);
- **fidelity**: machine, model, reference, engine, engine version, placement, dataset, context
  and chunks;
- **local programs**: machine, program and input file.

Builds whose version is `unknown` are never merged: they may differ.

The placement column names the devices, then the options under their llama.cpp names:
`Vulkan1, ngl 99`, or `ts 3/1` for `--tensor-split 3,1`. `default devices` means that the command
named none, so llama.cpp chose.

The trade-off pairs each speed with the fidelity measured on the same machine, engine, engine
version and devices. A speed without one shows `–` and stays out of the Pareto front: measure
its fidelity to place it. Fidelity records made before #80 do not say which devices they used:
their placement shows `–`, and they are paired by machine, engine and engine version only.

`edge-smith results archive` copies the results that deserve to be kept to the **archive**,
a directory outside the project, typically a clone of a private repository such as
`edge-smith-results`. It checks every file for private information first and stops if one
leaks, adds only the records the archive does not have yet, and rebuilds the archive's
`REPORT.md`. It never commits nor pushes: review the archive, then commit there.
`--dry-run` only counts what would be added. The archive layout, which other tools can
rely on, is described in [ARCHIVE.md](ARCHIVE.md).

### Where the archive is

By default the archive is `../edge-smith-results`, a directory next to the project, as set
in `config/results.toml`. Create it once, for example by cloning your results repository
there. To use another place on one machine, set the `EDGE_SMITH_RESULTS_ARCHIVE`
environment variable, which takes precedence over the file:

```powershell
$env:EDGE_SMITH_RESULTS_ARCHIVE = "$HOME\lab\edge-smith-results"
[Environment]::SetEnvironmentVariable("EDGE_SMITH_RESULTS_ARCHIVE", "$HOME\lab\edge-smith-results", "User")
```

The first line sets it for the current PowerShell session only; the second sets it for your
account (open a new terminal afterwards). Windows also offers *Edit environment variables
for your account* in the Start menu. On Linux and macOS, add the line below to
`~/.profile` or `~/.zshrc`:

```bash
export EDGE_SMITH_RESULTS_ARCHIVE="$HOME/lab/edge-smith-results"
```

The variable lives in your account, never in the repository: an absolute path often
contains your user name. It is also the contract with other tools: a program that analyses
the results, for example to recommend a model for a device, reads the archive through the
same variable and does not need edge-smith.

## 12. Security checks

```powershell
poetry run edge-smith security audit
poetry run edge-smith security audit --deep
poetry run edge-smith guard --all
poetry run edge-smith security install-hook
```

The audit changes nothing; each line says what to fix. `--deep` also re-hashes every model.
`guard --all` searches every versioned file for private information. See
[SECURITY.md](SECURITY.md) for what each check protects against.

## 13. Measuring well

- Plug the charger in, choose the best-performance power mode, and keep the same mode for
  every measurement of a series.
- Free the memory: aim for at least half of the RAM free before measuring, more for an
  integrated GPU, which borrows system RAM. Close heavy applications; Docker Desktop keeps a
  WSL virtual machine running, so quit it, then run `wsl --shutdown`. Engine memory is
  measured system-wide, plus the VRAM of the engine's own processes on NVIDIA GPUs where the
  driver reports it (local programs are measured process by process).
- Turn off automatic "optimisers" and boosters of the manufacturer's tools: they change
  priorities and power settings without telling you, so two runs would not be comparable.
- Do not use the machine while it measures.
- Write down the conditions (power mode, driver versions, what was closed) in
  `private/NOTES.md`.
- Run each measurement at least three times (`-r 3`, the default is 5) and look at the
  standard deviation in the result file.
- Laptops slow down when hot: let the machine cool between long sweeps.
- Plug nothing into the laptop's USB ports for power during a measurement, not even a
  cooling fan: on some laptops the extra draw triggers a hardware power brake that drops the
  GPU to its lowest clock while it generates (#54). Power such an accessory from another
  source. On NVIDIA GPUs, `nvidia-smi --query-gpu=clocks.sm,power.draw,clocks_event_reasons.hw_power_brake_slowdown --format=csv -l 2`
  shows the brake during a run.

## 14. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `error: ... is not downloaded` | run `edge-smith models download <name>` |
| `no fingerprint in models.lock.json` | the file was copied by hand: download it with edge-smith |
| `the release publishes no SHA-256 digest` | old release: pick a recent `tag` in `engines.toml` |
| `failed: ... out of memory` | lower `--ngl`, use `--override-tensor`, or a smaller quantization |
| a GPU is missing from `engines devices` | update the graphics driver; try the `vulkan` engine |
| `exit code 3221225477 (0xC0000005, access violation...)` | the engine crashed at start: with `sycl`, update the Intel graphics driver |
| `exit code 3221225781 (0xC0000135, a DLL is missing...)` | reinstall the engine: `edge-smith engines install --force <name>` |
| `no asset of release ... matches` | the `tag` names a release without binaries: pin a `bNNNNN` build |
| the commit is refused | the guard found private information: fix the file, never bypass |
| a record shows `engine_version` `b0` | the build was compiled without its number; edge-smith now records the release tag from `engines/manifest.json`. Records made before the fix keep `b0`: correct them in `results/` and in the archive alike, or archiving adds them twice |

## 15. Disk space

| What | Size |
|---|---|
| Engines (four backends) | about 2 GB |
| One small model in two quantizations | 5 to 8 GB |
| WikiText-2 | 1 MB |
| Reference logits per reference model | about 3 GB with the default chunks |

Models can live on an external SSD: `models/` may be a link (symbolic link or junction) to a
folder on that disk.
