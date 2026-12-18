# Plan: Route every Along harness only through the host inference config (umbrella)

Execution Mode: Role-Based
Order: 19 (parent; children feat--pi-custom-endpoint-support Order 20 and feat--interactive-harness-inference-launch Order 21)
Depends on: debt--compose-style-env-references (Order 7, `Endpoint.api_key` / `resolve_endpoint_key()` with `${NAME}`), debt--unified-repo-config-yaml (Order 8), feat--repo-test-along-home (Order 16, `cloud-test` endpoint and test home), bug--codex-acp-headless-gaps (Order 18, isolated `CODEX_HOME` via `runtime_home`)
Touches: Phase A: `scripts/alongkit/inference.py`, `scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/runner/base.py`, `scripts/alongkit/runner/deepseek.py`, `scripts/alongkit/runner/opencode.py`, `scripts/alongkit/commands/inference.py`, `tests/conformance/acp_probe.py`, `tests/support/local_inference.py`, `tests/along-home/config.yaml`, `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_runtime_adapters.py`, `tests/test_pipeline_orchestrator.py`, `tests/test_harness_routing.py` (new). Phase B: `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`, `docs/topic--autonomous-environment.md`

## How the three tickets fit (decision already taken)

This ticket is the parent; feat--pi-custom-endpoint-support (REQ-1 here) and feat--interactive-harness-inference-launch (REQ-4 here) are its children (`parent: feat--harness-config-only-routing`). Execution order: Phase A of this plan (shared resolver, login removal, `dsh`, dry-run, cloud health) -> Order 20 (Pi) -> Order 21 (interactive launch) -> Phase B of this plan (one normative text in the docs, end-to-end acceptance) -> close the parent last.

## Problem & Root Cause (verified in code)

- **Routing is opt-in today**: `along run <rt>` (`commands/ops.py` lines 297-470) only routes when `--inference` is passed (`use_inference`, line 312); without it the runner starts with whatever login the harness has. Pipeline stages route only when the stage sets `inference:` (`orchestrator.py` `_instantiate_stage_runner()` line 1582).
- **Host credentials leak into routed children**: `BaseRunner.build_env()` (`runner/base.py` line 302) copies every allow-listed var from `envcfg.load_env_vars()` before applying `Launch.env`. Allow lists carry login / provider vars: Claude `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CONFIG_DIR` and the prefix `CLAUDE_CODE_` (so `CLAUDE_CODE_OAUTH_TOKEN` passes) (`runner/claude.py` line 30); Codex `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `CODEX_HOME` (`runner/codex.py` line 29); OpenCode `OPENAI_*` (`runner/opencode.py` line 44); Pi `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` (`runner/pi.py` line 91); DSH `DEEPSEEK_*` (`runner/deepseek.py` line 35). `Launch.env` overrides only the keys it sets.
- **A second endpoint source**: `--base-url` on `along run` (ops.py line 356) and `base_url` on stages (orchestrator.py line 1580) feed `OPENAI_BASE_URL` for OpenCode (`supports_base_url = True`), bypassing the config.
- **`dsh` not routed**: `inference.RUNTIME_ALIASES` / `RUNTIME_API_MAP` (inference.py lines 37-51) have no `dsh`; `DeepSeekHarnessRunner.supports_base_url = False` (deepseek.py line 32). `pi` raises `InferenceUnsupported` (inference.py line 354; child Order 20).
- **Dry run starts servers**: ops.py calls `inference_mod.ensure(ep)` (line 422) before it looks at `dry_run`; `orchestrator._resolve_stage_inference()` (line 1526) calls `ensure` regardless of `self.dry_run`; `acp_probe._prepare_probe_inference()` (line 601) always ensures.
- **Cloud endpoints cannot pass the health probe**: `inference.health()` (line 225) GETs `<base_url><health_path>` (default `/health`) and `ensure()` (line 276) raises `InferenceUnavailable` when it fails and no `ensure` argv exists. Cloud APIs (DeepSeek, OpenAI-compatible services) have no unauthenticated `/health`, so a cloud endpoint is refused before launch.
- **Resolution is copied four times**: ops.py, orchestrator.py, commands/inference.py and acp_probe.py each do `resolve -> ensure -> runtime_launch` with their own error mapping.

## Design / Decisions

1. **Routed set**: `inference.ROUTED_RUNTIMES = ("claude", "codex", "opencode", "pi", "dsh")` (canonical names). `agy` / `antigravity` stays outside, labelled "subscription, Windows only" in output and docs; `generic` is not a model harness and is not routed.
2. **Routing is the default, not a flag (REQ-3, REQ-5)**: for a routed runtime, `along run` and pipeline stages always resolve an endpoint: `--inference <name>` / stage `inference: <name>` picks one, otherwise `inference.default`. No endpoint -> exit 2 with `"runtime '<rt>' is routed through ~/.along/config.yaml; set inference.default or pass --inference <name>"`. No login fallback exists. `--inference` stays accepted (explicit selection). Runner classes constructed directly (tests, `runner_factory`) are unchanged; enforcement sits at the entry points.
3. **One resolver**: `inference.prepare_launch(runtime, name=None, *, ensure_endpoint=True, host=None, env_map=None) -> Tuple[Endpoint, Launch]` raising the existing `InferenceNotConfigured` / `InferenceUnavailable` / `InferenceUnsupported`. Callers: ops.py, orchestrator.py, commands/inference.py, acp_probe.py, and Order 21's launcher. `ensure_endpoint=False` is what every dry run passes (REQ-6).
4. **Login removal (REQ-3)**: `inference.ROUTING_SCRUB_VARS` lists provider / login variables (`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CONFIG_DIR`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `CODEX_HOME`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`). `BaseRunner.build_env()` drops them from the host source and from `env_overrides` whenever `self.inference` is set, then applies `Launch.env` / `secret_env`. Codex additionally runs in the isolated `CODEX_HOME` from Order 18, so `~/.codex/auth.json` is not visible. `--base-url` and stage `base_url` are removed (error naming `inference.endpoints`), see Q5.
5. **`dsh` mapping (REQ-2)**: `RUNTIME_ALIASES["dsh"] = RUNTIME_ALIASES["deepseek"] = "dsh"`, `RUNTIME_API_MAP["dsh"] = "openai-chat"` (DeepSeek's API is OpenAI Chat Completions compatible). `runtime_launch("dsh", ...)` sets `DEEPSEEK_BASE_URL=<base_url>`, `DEEPSEEK_MODEL=<model>`, and the key in `secret_env["DEEPSEEK_API_KEY"]` (or the non-secret placeholder for keyless local servers). Missing `openai-chat` in `endpoint.apis` -> `InferenceUnsupported` -> exit 2. Step A3 verifies the wire API and whether `DEEPSEEK_BASE_URL` expects a `/v1` suffix against the installed `dsh --help` / docs before coding; the map entry changes if `dsh` speaks another API. `DeepSeekHarnessRunner` keeps `supports_base_url = False` and accepts `inference`.
6. **Cloud health (Q-new, default)**: new optional endpoint key `health_check: false` (default `true`). When false, `health()` is not called and `ensure()` returns the endpoint as is (an `ensure` argv together with `health_check: false` is a validation error). Validated in `hostconfig._validate_inference_endpoint()` (line 529) and the host schema. The test home `cloud-test` endpoint (Order 16) gets `health_check: false` in Step A5.
7. **Redaction (REQ-6)**: dry-run payloads already mask `secret_env` (`BaseRunner._redact_env_mapping()`, base.py line 266) and transcripts are scrubbed (`_scrub_secret_literals`, line 278). Phase A adds tests for the new paths (dsh key, scrubbed host vars, cloud endpoint) and for run records written by `handoff.create_run_record()` in non-adhoc dry runs.

## Steps

### Phase A (before the children)

#### Step A1: Shared resolver and mandatory routing (REQ-3, REQ-5)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/commands/inference.py`, `tests/conformance/acp_probe.py`, `tests/support/local_inference.py`.
- Add `ROUTED_RUNTIMES`, `is_routed(runtime)`, `prepare_launch()` (Decision 3).
- ops.py: for `canonical_runtime_name(target_subcmd) in ROUTED_RUNTIMES`, always call `prepare_launch(target_subcmd, inference_name, ensure_endpoint=not dry_run)`; map errors to the current exit codes (2 config / unsupported, 1 unavailable).
- orchestrator.py: `_instantiate_stage_runner()` resolves for routed runtimes even without `stage["inference"]` when `runner_factory is None`; `_resolve_stage_inference()` passes `ensure_endpoint=not self.dry_run`. The up-front check in `_unsupported_stage_option()` reports a missing endpoint before side effects.
- commands/inference.py `_handle_env()` and acp_probe `_prepare_probe_inference()` use `prepare_launch()`; `--help` text lists all routed runtimes.

#### Step A2: Remove login sources from routed children (REQ-3)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/runner/base.py`, `scripts/alongkit/runner/opencode.py`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/orchestrator.py`.
- `ROUTING_SCRUB_VARS` (Decision 4) and the scrub in `BaseRunner.build_env()` when `self.inference is not None`.
- Remove `--base-url` (ops.py) and stage `base_url` (orchestrator.py, `SUPPORTED_STAGE_OPTIONS` of `OpenCodeRunner`); a stale use fails with exit 2 and the migration hint. `OpenCodeRunner.supports_base_url` and its `OPENAI_BASE_URL` wiring go.

#### Step A3: `dsh` routing (REQ-2)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/runner/deepseek.py`.
- Verify the `dsh` wire API and URL form first (Decision 5), record the result in the docstring, then add the alias, API map entry and `runtime_launch` branch. `DeepSeekHarnessRunner.SUPPORTED_STAGE_OPTIONS` gains `inference`.

#### Step A4: Dry run never ensures (REQ-6)
- **Files**: `scripts/alongkit/commands/ops.py`, `scripts/alongkit/orchestrator.py`, `tests/conformance/acp_probe.py`.
- Covered by `ensure_endpoint=not dry_run` in A1; acp_probe has no dry run and keeps ensuring.

#### Step A5: Cloud endpoints (`health_check: false`)
- **Files**: `scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`, `scripts/alongkit/inference.py`, `tests/along-home/config.yaml` (one key on `cloud-test`).
- Decision 6. `Endpoint` gains `health_check: bool = True`; `commands/inference.py show` prints it.

#### Step A6: Hermetic tests for Phase A
- **Files**: `tests/test_harness_routing.py` (new), `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_runtime_adapters.py`, `tests/test_pipeline_orchestrator.py`.
- With a temp `ALONG_HOME` (Order 9 helper) and a host config fixture holding a local endpoint and a cloud endpoint (`health_check: false`, `api_key: "${CLOUD_KEY}"`), no network (`inference.health` patched):
  - `along run claude --dry-run --adhoc` without `--inference` uses `inference.default`; without a default it exits 2 and no process starts.
  - Dry run never calls `inference.ensure` (patched to raise) in ops.py and in a dry-run pipeline.
  - Routed child env contains none of `ROUTING_SCRUB_VARS` from the host (set `CLAUDE_CODE_OAUTH_TOKEN`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` in the fake host env) except the values `Launch` sets.
  - `dsh`: env mapping, `secret_env` key redacted in the dry-run payload and transcript, refusal (exit 2) for an endpoint without `openai-chat`.
  - `--base-url` exits 2 with the hint; `agy` is untouched by routing.
  - Cloud endpoint: no health request, launch built.
- Update existing tests that rely on `--base-url` or on unrouted `along run` (these tests encode behavior this issue changes).

### Phase B (after Order 20 and Order 21)

#### Step B1: One normative text in the docs (REQ-7)
- **Files**: `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`, `docs/topic--autonomous-environment.md`.
- Check `doc-manual-lock` (none of these files carries `write_policy: manual` today) and `doc-routing-compliance`. Insert the same "Routing rule" block (the five numbered points of this ticket, including the `agy` exception) verbatim in the three runtime docs; update the runtime table (five harnesses, wire APIs, env, `health_check`), remove `--base-url`, document `along inference launch` (from Order 21). Run `along kb-sync`.
- A doc test asserts the rule block is byte-identical in each file (guards drift).

#### Step B2: End-to-end acceptance
- On the maintainer's Windows host with the local llama.cpp endpoint: `along run <rt> --adhoc -p "<short brief>"` for claude, codex, opencode, pi, dsh (no `--inference`; default endpoint) and `along inference launch <rt>` smoke for each. Cloud live runs wait for a cloud endpoint with a key (Q3); hermetic cloud tests from A6 cover the rest.

## Verification Plan
- Phase A: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py tests/test_inference.py tests/test_inference_cli.py tests/test_runtime_adapters.py tests/test_pipeline_orchestrator.py tests/test_hostconfig.py -q`
- Phase B: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docs.py -q`, then `python .along/scripts/test.py -q`.
- Opt-in live: `ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_inference_integration.py -q` (test home from Order 16).
- `along lint`, `along sanitize`, `python scripts/along_kb_sync.py --check`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 Pi via run-scoped `PI_CODING_AGENT_DIR/models.json` | child feat--pi-custom-endpoint-support (Order 20); B2 |
| REQ-2 `dsh` mapping and wire-API refusal | A3, A6 |
| REQ-3 config as the only inference source; login paths removed | A1, A2, A6 (Codex home: Order 18) |
| REQ-4 interactive launch for all five harnesses | child feat--interactive-harness-inference-launch (Order 21); B2 |
| REQ-5 no endpoint -> non-zero, no login fallback | A1, A6 |
| REQ-6 dry run never ensures; secrets redacted | A1, A4, A6 |
| REQ-7 rule written in the docs in the same words, `agy` exception | B1 |

## Risks & Edge Cases
- **Behavior change for users who run `along run claude` on a subscription**: after Phase A that exits 2 until `inference.default` is set. This is the ticket's rule; the error text says exactly what to add. `agy` is the documented exception.
- **Pipelines with `base_url` stages** fail validation after A2; the message names the replacement (`inference: <name>`).
- **`dsh` wire API unverified**: A3 verifies before coding; if `dsh` cannot take a custom base URL at all, `dsh` is refused with `InferenceUnsupported` and REQ-2 is reported as blocked upstream rather than faked.
- **Scrub list completeness**: new provider login variables appear over time; the list lives in one constant with a test per runtime.
- **`health_check: false` hides a dead cloud endpoint** until the first request; the harness error is surfaced verbatim (with secrets scrubbed).

## Open questions for the operator
- **Q1 (overlap with the two siblings)**: resolved as parent + two children; the children land between Phase A and Phase B and the parent closes last. Default: as decided.
- **Q2 (command surface for REQ-4)**: `along inference launch <runtime> [<endpoint>] [--dry-run] [--model] [-- <args>]` (implemented in Order 21), not five top-level `along <harness>` commands. REQ-4 is read with that syntax. Default: `along inference launch`.
- **Q3 (live cloud testing)**: hermetic mock endpoints in the default run; opt-in live cloud runs use the `cloud-test` endpoint of `tests/along-home/` with `ALONG_TEST_CLOUD_API_KEY` in `tests/along-home/.env`; the operator's `~/.along/config.yaml` is used only for manual Step B2 runs. Default: yes.
- **Q4 (`along env` config propagation)**: DECIDED 2026-12-18: filed as debt--docker-config-and-env-file (Order 17b). Each environment folder becomes the pair `config.yaml` (ro bind at `/home/along/.along/config.yaml`) + `.env` (via `env_file:`), login volumes and `secrets.env` are dropped. Out of scope here.

## Operator decisions (2026-12-18)
- **Scope of the routing rule**: it applies only to harness processes that Along itself starts (`along run`, orchestrator stages, daemon and pipelines, `along inference launch`). An operator who opens Claude, Codex or another harness on their own machine under their own login is not affected; Along only installs hooks and gates there. The docs text (Phase B) states this explicitly.
- **Endpoint names are free-form**: `inference.endpoints` is a mapping with any names; `inference.default` is only a pointer to one of them. Selection order: stage `inference:` / command `--inference <name>` -> `inference.default` -> exit 2 with a hint. No fixed names such as `local` / `cloud` anywhere in code or docs (test endpoint names in `tests/along-home/config.yaml` are just names).
- **Default runtime**: the runtime is chosen the same way (stage / role / `--runtime` -> configured default runtime from `along config set --runtime`); there is no built-in "main" runtime and no implicit fallback.
- **Q5 (`--base-url`)**: remove it (and stage `base_url`) rather than map it onto a synthetic endpoint. Default: remove, with an error that names `inference.endpoints`.
- **Q6 (cloud health)**: `health_check: false` per endpoint. Default: yes.
