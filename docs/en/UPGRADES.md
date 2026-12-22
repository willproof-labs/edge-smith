# What a typical laptop cannot do, and the upgrades that unlock it

*[Version française](../fr/UPGRADES.md)*

Reference machine: an x86 laptop with 16 GB of RAM, a **4 GB** NVIDIA GPU (narrow memory
bus) and an Intel iGPU. The limit is not compute power but **fast memory**: 4 GB of VRAM, and
system RAM shared by the CPU, the iGPU and the operating system.

## What was deliberately left out

| Test | Why not now | What unlocks it |
|---|---|---|
| **Full coding agent** (Aider Polyglot: 225 exercises, 6 languages, several turns with test feedback) | the models that fit in 4 GB are too small to follow a multi-turn file-editing format reliably; a 12B model only runs with partial offload, and with 10 to 30k tokens of context per exercise the campaign would take days: it would mostly measure slowness | 16 GB of VRAM or more, or 32 GB of unified memory or more |
| **Multi-turn BFCL** (`multi_turn_*`) | long contexts: same speed problem with partial offload | same |
| **Gemma 4 26B A4B and 31B** | too large for 16 GB of RAM plus 4 GB of VRAM | 32 GB or more (26B A4B); 24 GB of VRAM or 48 GB of unified memory (31B) |
| **Gemma 4 MTP speculative decoding** | support still unstable in llama.cpp, and published gains are modest (about +1 to 2 tokens/s on phones, around 13 % on a laptop RTX 4060); to re-evaluate with each llama.cpp update | a llama.cpp version that supports it properly (no hardware) |
| **ROCm (AMD) backend and NPUs** | no AMD GPU nor NPU on this machine | scenarios 2 and 3 |
| **iOS / macOS performance** | Xcode, Core ML and Metal require a Mac | scenario 4 |
| **Realistic Android performance** | an emulator does not reflect a real phone (GPU, NPU, thermal limits) | scenario 5 |

When one of these tests becomes possible, edge-smith will call the existing tool (Aider's
official harness, the multi-turn subsets of BFCL in EvalScope...) rather than write one.

## Check your own machine (free)

`edge-smith hardware` records in `private/hardware-full.json` (never versioned) the machine
model and the installed memory modules. Two questions decide which scenarios are open:

1. **Can the RAM be extended?** The manufacturer's documentation gives a "validated"
   maximum, often below what the processor actually accepts.
2. **Is there a Thunderbolt 4 / USB4 port?** It is the condition of scenario 1.

### Scenario 0: more RAM

- **Unlocks**: larger mixture-of-experts models (for example Gemma 4 26B A4B, about 4B active
  parameters per token) in Q4, with the experts in RAM (`--n-cpu-moe`) and the rest on the
  GPU; more room for partial offload.
- **Does not change**: speed. Memory bandwidth and VRAM stay the same: large models will
  run, slowly. It is a quality bench, not a fluid experience.
- **Price**: memory prices soared in 2026. Compare new and used; buy two identical modules
  to keep dual channel; refuse ECC or RDIMM modules; test with MemTest86 on arrival.
- **Verdict**: useful only to evaluate larger models. An external GPU or a dedicated machine
  unlocks more for the same budget.
- **Measured** (November 2026, 16 to 64 GB of DDR4-3200, two identical modules, #54): with
  the same models, speed did not change beyond the noise (Gemma 4 E2B on the NVIDIA GPU:
  51.0 then 50.5 tokens/s in generation; E4B: 26.1 then 26.0), and fidelity was identical to
  the last digit. The iGPU now sees 32 GB of shared memory. The larger models this opens are
  still to be measured.

## The scenarios

Memory and graphics card prices are very unstable in 2026 (strong demand from AI): the
figures below are orders of magnitude, **to check again when buying**.

### 1. External GPU (Thunderbolt): unlocks coding agents

An eGPU enclosure and a 16 GB desktop card. For inference, the Thunderbolt link only slows
down model loading, not generation, since everything then stays in the card's VRAM.

| Card | VRAM / bandwidth | Interest |
|---|---|---|
| **AMD RX 9060 XT 16 GB** | 16 GB, about 320 GB/s | adds the **AMD** target (Vulkan and ROCm) to the bench, at a lower price: two boxes ticked at once |
| **NVIDIA RTX 5060 Ti 16 GB** | 16 GB, about 448 GB/s | faster, CUDA ecosystem; inflated street price (about 820-840 EUR end of August 2026, for a launch price of 449 EUR) |

Unlocks: a 12B model fully on the GPU with a long context, Aider Polyglot and multi-turn BFCL
on 12B, E4B in Q8.

### 2. AMD Ryzen AI Max+ 395 mini PC ("Strix Halo"): unlocks large models and AMD iGPUs

Up to 128 GB of unified memory shared with a powerful integrated Radeon GPU, plus an AMD NPU.
Example seen: GMKtec EVO-X2 128 GB at 2,249 EUR in August 2025, probably more today.
Unlocks: 26B A4B and 31B, coding-agent campaigns, and an AMD bench representative of recent
"AI PCs".

### 3. Recent Intel Core Ultra laptop: unlocks the Intel NPU

An integrated Arc GPU far more capable than older Intel iGPUs, plus an NPU, through OpenVINO
(already listed, disabled, in `config/engines.toml`). Lower priority: worth it only if many
of your target users have such machines.

### 4. A Mac (required for Apple targets)

Without a Mac you can neither build nor test an iPhone/iPad app, and you do not measure
Metal, MLX or Core ML. Base Mac mini M6 (16 GB) at 1,050 EUR in August 2026. If the budget
allows, aim for 24 to 32 GB of unified memory: it sets the model size, as VRAM does on a PC.

### 5. A real recent Android phone (required for the Android target)

Ideally a recent high-end Snapdragon SoC: llama.cpp publishes a build that uses its CPU, its
Adreno GPU and its Hexagon NPU. A mid-range phone as well checks that the app stays usable
for most users.

## Recommended order for a multi-platform goal

1. **Free checks** (extensible RAM, Thunderbolt): see above.
2. **Mac** (scenario 4) and **Android phone** (scenario 5): without them, two of your targets
   cannot be tested at all.
3. **16 GB AMD eGPU** (scenario 1) for local coding agents: it adds the AMD target too.
4. **Strix Halo** (scenario 2) only for models larger than 12B.

Price sources: [tech-insider.org (RTX 5060 Ti / RX 9060 XT, August 2026)](https://tech-insider.org/fr/rtx-5060-ti-vs-rx-9060-xt-2026/),
[overclocking.com (Ryzen AI Max+ 395, August 2025)](https://overclocking.com/?p=222654),
[MacG (Mac mini, August 2026)](https://www.macg.co/mac/2026/08/de-700-eu-1-050-eu-en-moins-de-deux-ans-le-tarif-du-mac-mini-nen-finit-plus-de-bouger-310595).
Speculative decoding: [aiweekly.co](https://aiweekly.co/alerts/llamacpp-adds-gemma-4-e2be4b-mtp-assistant-support),
[point.free](https://point.free/blog/gemma-4-mtp/).
