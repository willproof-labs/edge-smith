# Results archive

*[Version française](../fr/ARCHIVE.md)*

## Why an archive

Measurements stay on the machine that made them, in `results/`, which git ignores: you can
measure as often as you like, including failed or noisy runs. Archiving is a deliberate
step. `edge-smith results archive` copies the results that deserve to be kept to an
**archive**, a directory outside the project, typically a clone of a private repository
such as `edge-smith-results`. The code repository can then be public without carrying the
history of your machines.

Archiving is not publishing: the archive keeps everything worth keeping, for you. Sharing
a selection of results with others is a separate step, to be designed when it is needed.

## Where it is

| Source | Example | Priority |
|---|---|---|
| `EDGE_SMITH_RESULTS_ARCHIVE` environment variable, set on one machine | `~/lab/edge-smith-results` | used when it is set |
| `archive` in `config/results.toml`, versioned | `../edge-smith-results` | the default |

Relative paths are resolved against the edge-smith project root, so the default is a
directory next to the project. The archive must exist: edge-smith never creates it, so a
typo never scatters results in a stray directory. How to set the variable is explained in
the [guide](GUIDE.md).

## Layout

```text
edge-smith-results/
  edge-smith-archive.json     format version, written by edge-smith
  REPORT.md                   rebuilt each time results are archived
  hardware/<alias>.json       public summary of each machine
  speed/<alias>.jsonl         one measurement per line
  fidelity/<alias>.jsonl
  program/<alias>.jsonl
```

One file per machine and per kind: several machines add to the same archive without
conflicts. Archiving merges JSON Lines files line by line, so archiving twice adds nothing.

## Records

Each line of a `.jsonl` file is one JSON object:

| Field | Meaning |
|---|---|
| `kind` | `speed`, `fidelity` or `program` |
| `machine` | the machine alias, never its real name |
| `day` | ISO day of the measurement; times are never published |
| `model` | model reference (`gemma4-e2b:Q4_K_M`) or program name |
| `engine`, `engine_version` | llama.cpp backend and build, or program kind and fingerprint |
| `engine_version_source` | where `engine_version` comes from: `build` (the binary named itself), `install-manifest` (the release recorded at install time, for a build that reports build 0), `fingerprint` (a program's files), or `unknown`; absent from records made before 6 November 2026 |
| `placement` | how the work was placed (devices, splits, threads) or which inputs were used |
| `metrics` | measured values, `null` when a value could not be measured |
| `hardware` | public hardware summary, or `null` |
| `notes` | free text; `failed: ...` marks a run that failed |

Main metrics by kind:

| Kind | Metrics |
|---|---|
| `speed` | `pp_tokens_per_s`, `tg_tokens_per_s`, `pp_stddev`, `tg_stddev`, `vram_peak_mb`, `vram_process_peak_mb`, `ram_peak_mb` |
| `fidelity` | `ppl`, `kld`, `same_top_p` (`placement` also holds `reference`, `dataset`, `context` and `chunks`; records made before #80 hold only these four, without the devices and layers) |
| `program` | `n_inputs`, `first_response_s`, `latency_p50_ms`, `latency_p95_ms`, `throughput_per_s`, `total_s`, `peak_rss_mb` |

`hardware/<alias>.json` holds the `alias`, the `os` family and, unless the privacy policy
forbids it, `cpu`, `ram` and `gpus`.

### Memory fields

Memory values are in MiB. `vram_peak_mb` and `ram_peak_mb` are peaks of an **increase**:
the highest level sampled during the run, every half second, minus the level measured just
before it. The other fields are peaks of the memory used by the run's own processes, which
did not exist before the run. A spike shorter than the sampling interval can be missed.

| Field | What it measures | `0` means | `null` means |
|---|---|---|---|
| `vram_peak_mb` | memory used on **all NVIDIA GPUs** together, for the whole system, read with `nvidia-smi`; no other GPU is covered | no increase on any NVIDIA GPU, as for a run on the CPU or on an integrated GPU: a measurement, not "no video memory" | `nvidia-smi` is not available |
| `vram_process_peak_mb` | memory used on NVIDIA GPUs by the **processes this run started** (the engine), read with `nvidia-smi --query-compute-apps`; other programs do not count; absent from records made before #12 | the run's processes used no NVIDIA GPU, as for a run on the CPU or on an integrated GPU | `nvidia-smi` is not available, or the driver hid the value at least once: Windows can report `[N/A]` for laptop and consumer GPUs (WDDM mode) |
| `ram_peak_mb` | RAM used by the **whole system**, read with psutil; it includes the memory an integrated GPU borrows from the RAM, and the memory of any other program | no increase | psutil is not available |
| `peak_rss_mb` | resident memory of the **program's own processes** (program records only) | | not measurable |

`vram_peak_mb` and `ram_peak_mb` describe the whole system: close other programs before
measuring. Their meaning is part of format 1: measuring something else uses a new field or a
new format version, never the same name. This is why the VRAM of the engine's processes has
its own field, `vram_process_peak_mb`.

## Format version

`edge-smith-archive.json` names the layout:

```json
{
  "format": 1,
  "producer": "edge-smith"
}
```

The number changes only when the layout or the meaning of a field changes in a way that
would mislead a reader; adding a field does not change it. edge-smith refuses to add
results to an archive of another format.

## Reading the archive from another tool

A tool that analyses results, for example to recommend a model for a device, needs only the
archive, not edge-smith:

1. find the archive through `EDGE_SMITH_RESULTS_ARCHIVE`;
2. check that `edge-smith-archive.json` names a format it understands;
3. read every `*/*.jsonl` file line by line, and ignore the fields it does not know.

It must treat the archive as read-only: edge-smith is its only writer.
