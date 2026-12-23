---
protocol: along
protocol_version: "4.9.1"
slug: strata-vs-llamacpp-speed
type: spike
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [inference, local-llm, benchmark]
blocked_by: []
related: [task--llmhost-concurrency-lock-and-scoping, feat--host-local-inference-endpoint]
read_roots: [D:/Tools/LLMHost]
---

# Compare Strata and llama.cpp decode/prefill speed on the same local GGUF

## Question
Is Strata (github.com/Niko1221/Strata, Terminal/Control 0.1.92, installed by the user in `D:\Tools\LLMHost\strata`) faster than upstream llama.cpp `llama-server` on this machine (RTX 5080 16 GB) for the same model file?

The existing LLMHost setup stays untouched: llama.cpp keeps port 8080 and its scripts. Strata runs beside it on its own port, with its state and data kept under `D:\Tools\LLMHost\strata*`, not in `%LOCALAPPDATA%`.

## Findings so far (2026-12-23)
- `D:\Tools\LLMHost\strata-control` is byte-identical to `D:\Tools\LLMHost\strata\control` (same commit `715c2c3b`, empty `diff -r`), so it is not needed.
- The engine is not bundled (`strata\engine-bundle` is empty). `strata launch` or `strata update` downloads it from the project's signed release feed; this needs the user's go-ahead.
- Strata runs only its own model families (`SUPPORTED_FAMILIES` in `strata_control/custom_models.py`: Qwen3.8-Flash-Next, Qwen3.6-35B-A3B, Ornith-1.5-35B-A3B, HY-4 Flash, Inkling, Ling, Nemochonk, Qwen4). The dense `Qwen3.8-27B-UD-IQ3_XXS.gguf` of LLMHost profile `qwen38` is not among them.
- `Ornith-1.5-35B-Q4_K_M.gguf` (LLMHost profile `ornith`) is a supported family and size, so it is the like-for-like model for the comparison.

## Baseline: llama.cpp (2026-12-23)
`bench.ps1 -Runs 2`, LLMHost profile `ornith` as used day to day (build 13378, ctx 131072, KV q8_0, `n-cpu-moe 18`, no MTP):
- Cold start 21.2 s; VRAM 15.7 / 16.3 GB.
- Decode (512-token code answer): 56.6 and 43.6 tok/s, average 50.1.
- Prefill (~8K tokens): 815 and 1319 tok/s, average 1067.

## Second model requested: Qwen4-35B-A3B Heretic v2, Q3
Not on disk. Strata's own Qwen4 catalog (`strata_control/qwen4_family.py`, `GGUF_QUANTS`) has no Heretic build, only Unsloth, ISTA-DASLab GSQ-RCO, SC117 and Abiray abliterated, AtomicChat uncensored and UkisAI builds. Whether Strata runs a non-catalog Qwen4 GGUF through `--model-path` is unverified until the file is on disk. Candidate files (all Apache-2.0, arch `qwen4exp`): synthetic0x `Qwen4-35B-A3B-Heretic-Q3_K_M.gguf` 29 GB plus the 1.30 MiB V2 dense-only LoRA; aimeri Q3_K_M 29 GB; OS-Software v3 UD-Q3_K_XL 30.9 GB in two shards (v2 is superseded there).

## Model switch: Meta Muse-Glimmer 1.5 30B (user request, 2026-12-23)
The user chose Muse-Glimmer 1.5 30B instead of the Qwen4 Heretic build. It is a Strata catalog family (`glimmer`, engine component `strata-glimmer`, `strata_control/glimmer_family.py`), and the LLMHost llama.cpp build knows the `muse-glimmer` architecture (string present in `bin\llama.dll`). Not on disk. Candidate: Unsloth `Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf` (15,686,273,120 B, revision `3fd47b68` pinned by Strata).

No Strata engine is installed: `strata\engine-bundle` holds only `.gitignore`, and the downloaded installer `Strata-0.2.40-windows-x64-setup.exe` (97.5 MB) does not carry one. The engine comes from Strata's signed release feed at first launch.

## Muse-Glimmer progress (2026-12-23)
- Model downloaded to `D:\Tools\LLMHost\models`, SHA-256 matches Strata's pin. Hard-linked (no copy) into `strata-state\data\models\glimmer-UD-Q4_K_XL`, the folder `strata models explain` names; `strata scan` still calls the file unknown, but the launch plan counts it as present.
- Strata engine 0.1.91 `windows-x86_64-cuda-cuda13` (548 MB) installed into `strata-state\components` with `strata update --no-control`. It holds `strata.exe` and `strata-vision.exe` only; Glimmer needs the separate `strata-glimmer` program, which `strata launch` fetches.
- `strata launch --plan` for `--family glimmer --model UD-Q4_K_XL` still wants 3.7 GB more even with `--vision off --drafting off`: the DFlash-2 drafter `dflash-Muse-Glimmer-1.5-30B-Q4_K.gguf` (1.65 GB) and `mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf` (2.06 GB).
- llama.cpp build 13378 on Glimmer UD-Q4_K_XL, port 8081, `-c 32768`, KV q8_0, automatic fit (layer 0 ended on CPU, which disabled flash attention there), client-side streaming bench (`bench-openai.ps1`, 2 runs): cold start 8.8 s, VRAM 15.2 GB, decode 28.0 / 28.8 tok/s (avg 28.4), prefill ~8.2K tokens 1838 / 1832 tok/s (avg 1835). Server-side timings agree (decode 27.8-28.6, prefill 1894-1900).

## Strata on Muse-Glimmer UD-Q4_K_XL (2026-12-23)
- `strata launch --family glimmer --model UD-Q4_K_XL --context 32k --vision off --drafting off --parallel 1 --port 8090` fetched the `strata-glimmer` engine 0.1.91 (cuda13) and the DFlash-2 drafter, ignored the hard-linked file and downloaded the full 15.7 GB model again into `strata-state\Strata-data\models\glimmer` (its plan had said 3.7 GB). The copy was SHA-256 identical and was replaced by a hard link afterwards. Cold start about 30 s.
- The engine started with `--draft` despite `--drafting off`, and ignored `--vram-reserve-mib` ("ignoring unknown argument"). Placement: 14.45 GiB on the card, 6 layers of FFN split to CPU; card memory 16.9 / 17.1 GB used, PCIe RX 10-27 GB/s during generation (spill into shared memory).
- Speed: decode 1.6-2.3 tok/s (server and client agree), prefill 25-30 tok/s (8144-token prompt took 274 s), DFlash-2 acceptance 15-17%. The 2-run bench was stopped after one run; a short check after a restart gave the same 2.0 tok/s decode and 27 tok/s prefill.
- Versus llama.cpp on the same file: about 14x slower decode and about 65x slower prefill. Strata itself warned "may run slower" for this build on a 16 GB card; its recommended 16 GB build is `GSQ-RCO-IQ3_XXS` (12.6 GB, "full GPU + DFlash-2").

## Hypothesis
Strata's expert offloading (MoE experts in RAM, dense part on the GPU) gives higher decode speed than llama.cpp for Ornith-35B-A3B Q4_K_M (21.7 GB), which does not fit the 16 GB card whole.

## Timebox
One session.

## Acceptance Criteria
- [x] Both engines serve the same model file at the same context, one at a time, with the same prompts (code generation decode and ~8K-token prefill). Done on `Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf` at 32K (the user switched from Ornith, which was measured on llama.cpp only).
- [x] Decode and prefill tokens/s, VRAM use and cold-start time recorded for both (sections above).
- [x] Outcome recorded with a recommendation (adopt, keep watching, or drop).

## Outcome
**Drop Strata** (user decision, 2026-12-23). On this machine (RTX 5080 16 GB, Ryzen 9 9950X, 64 GB RAM) and Muse-Glimmer UD-Q4_K_XL at 32K, llama.cpp decodes at ~28-31 tok/s and prefills at ~1835-1960 tok/s; Strata 0.1.91 decodes at ~2 tok/s and prefills at ~27 tok/s, because its `strata-glimmer` engine overfills the card and spills into shared memory, and it ignored `--drafting off` and `--vram-reserve-mib`. It also re-downloaded a model it had been given. Strata's recommended 16 GB build (`GSQ-RCO-IQ3_XXS`) was not tried.

Clean-up: `D:\Tools\LLMHost\strata`, `strata-control` and `strata-state` deleted; no registry, shortcut, AppData or PATH traces were found outside them. The installer and the Control zip in the user's Downloads folder were left.

Kept: `D:\Tools\LLMHost\models\Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf` with a new LLMHost profile `glimmer` (32K, KV q8_0) and `start-glimmer-32k.cmd`. `config.ps1` gained `Ngl = 'auto'`, which omits `--n-gpu-layers` so llama-server fits layers to free VRAM (a fixed `-ngl 99` disables that fit). Checked through the launcher: cold start 19.3 s, VRAM 15.7 GB, `bench.ps1 -Runs 2` decode 30.8 / 30.5 tok/s, prefill 1944 / 1973 tok/s.

Follow-up the same day (user request): the profile now runs at 72K (`Ctx = 73728`) and the launcher is `start-muse-glimmer-72k.cmd`. At 72K with KV q8_0: cold start 22.5 s, VRAM 15.5 GB, decode 22.9 / 23.4 tok/s, prefill 1766 / 1715 tok/s (more layers go to the CPU to make room for the cache). A trial of KV q4_0 at 72K (extra args to `start-server.ps1`) collapsed decode to 0.77 tok/s and was dropped; q8_0 stays.
