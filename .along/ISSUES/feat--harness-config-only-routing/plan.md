# Plan: Route every Along harness only through the host inference config (umbrella)

Execution Mode: Role-Based
Order: 19 (parent; children feat--pi-custom-endpoint-support Order 20 and feat--interactive-harness-inference-launch Order 21). Execution: Phase A (this plan, Steps A1-A6) -> Order 20 -> Order 21 -> Phase B (this plan, Steps B1-B2) -> close this issue last.
Depends on: debt--compose-style-env-references (Order 7, `Endpoint.api_key` / `resolve_endpoint_key()` with `${NAME}`), debt--unified-repo-config-yaml (Order 8), bug--test-runs-pollute-global-diagnostics (Order 9) and debt--test-temp-dir-leak (Order 10, `tests/hermetic.py` `along_home(self)`), feat--repo-test-along-home (Order 16, `cloud-test` endpoint and test home), bug--codex-acp-headless-gaps (Order 18, isolated `CODEX_HOME` via `runtime_home`)
Touches: Phase A: `scripts/alongkit/inference.py`, `scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/runner/base.py`, `scripts/alongkit/runner/deepseek.py`, `scripts/alongkit/runner/opencode.py`, `scripts/alongkit/commands/inference.py`, `tests/conformance/acp_probe.py`, `tests/support/local_inference.py`, `tests/along-home/config.yaml`, `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_runtime_adapters.py`, `tests/test_pipeline_orchestrator.py`, `tests/test_hostconfig.py`, `tests/test_harness_routing.py` (new). Phase B: `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`, `docs/topic--autonomous-environment.md`, `tests/test_docs.py`

## How the three tickets fit (decision already taken)

This ticket is the parent; feat--pi-custom-endpoint-support (REQ-1 here) and feat--interactive-harness-inference-launch (REQ-4 here) are its children (`parent: feat--harness-config-only-routing`). Execution order: Phase A of this plan (shared resolver, login removal, `dsh`, dry-run, cloud health) -> Order 20 (Pi) -> Order 21 (interactive launch) -> Phase B of this plan (one normative text in the docs, end-to-end acceptance) -> close the parent last.

Code state assumed by this plan: Orders 7 and 8 have landed, so `Endpoint` carries `api_key` (not `api_key_env`) and `resolve_endpoint_key(endpoint, env_map) -> (value, var_name, is_secret)` follows Order 7. Line numbers below were verified on 2026-12-18 against the pre-Order-7 tree; after Orders 7-18 land, locate each symbol by name (`grep -n "def <name>"`), the line numbers are only a guide.

## Problem & Root Cause (verified in code)

- **Routing is opt-in today**: `along run <rt>` (`commands/ops.py` `handle_run_command()` line 201; runner branch lines 297-470) only routes when `--inference` is passed (`use_inference`, line 312; inference block lines 411-431); without it the runner starts with whatever login the harness has. Pipeline stages route only when the stage sets `inference:` (`orchestrator.py` `PipelineOrchestrator._instantiate_stage_runner()` line 1541, the `if stage.get("inference")` check at line 1582).
- **Host credentials leak into routed children**: `BaseRunner.build_env()` (`runner/base.py` line 302) copies every allow-listed var from `envcfg.load_env_vars()` (line 308) before applying `env_overrides` (line 321) and `Launch.env` / `secret_env` (lines 323-329). Allow lists carry login / provider vars: Claude `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CONFIG_DIR` and the prefix `CLAUDE_CODE_` (so `CLAUDE_CODE_OAUTH_TOKEN` passes) (`runner/claude.py` lines 30-36); Codex `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `CODEX_HOME` (`runner/codex.py` line 29); OpenCode `OPENAI_*` (`runner/opencode.py` line 44); Pi `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` (`runner/pi.py` line 91); DSH `DEEPSEEK_*` (`runner/deepseek.py` lines 35-44). `Launch.env` overrides only the keys it sets.
- **A second endpoint source**: `--base-url` on `along run` (ops.py lines 356-357, mutual-exclusion check line 407, wiring lines 433-437) and `base_url` on stages (orchestrator.py lines 1580-1581, validation in `_unsupported_stage_option()` lines 1592-1622) feed `OPENAI_BASE_URL` for OpenCode (`OpenCodeRunner.supports_base_url = True` line 41, `SUPPORTED_STAGE_OPTIONS = {"base_url", "inference"}` line 42, `build_env()` override lines 231-236), bypassing the config.
- **`dsh` not routed**: `inference.RUNTIME_ALIASES` / `RUNTIME_API_MAP` (inference.py lines 37-51) have no `dsh`; `DeepSeekHarnessRunner.supports_base_url = False` (deepseek.py line 32); `DeepSeekHarnessRunner.runtime = "deepseek"` while `RUNNER_MAP` (`runner/__init__.py` lines 25-31) maps both `deepseek` and `dsh` to it. `pi` raises `InferenceUnsupported` (inference.py lines 353-357; child Order 20).
- **Dry run starts servers**: ops.py calls `inference_mod.ensure(ep)` (line 422) before it looks at `dry_run`; `orchestrator._resolve_stage_inference()` (line 1527, `ensure` at line 1535) calls `ensure` regardless of `self.dry_run`; `acp_probe._prepare_probe_inference()` (line 601) always ensures; `commands/inference.py` `_handle_env()` (line 235) ensures unless `--no-ensure`.
- **Cloud endpoints cannot pass the health probe**: `inference.health()` (line 225) GETs `<base_url><health_path>` (default `/health`) and `ensure()` (line 276) raises `InferenceUnavailable` when it fails and no `ensure` argv exists. Cloud APIs (DeepSeek, OpenAI-compatible services) have no unauthenticated `/health`, so a cloud endpoint is refused before launch.
- **Resolution is copied four times**: ops.py, orchestrator.py, commands/inference.py and acp_probe.py each do `resolve -> ensure -> runtime_launch` with their own error mapping.

## Design / Decisions

1. **Routed set**: `inference.ROUTED_RUNTIMES: Tuple[str, ...] = ("claude", "codex", "opencode", "pi", "dsh")` (canonical names). `agy` / `antigravity` stays outside, labelled "subscription, Windows only" in output and docs; `generic` is not a model harness and is not routed.
2. **Routing is the default, not a flag (REQ-3, REQ-5)**: for a routed runtime, `along run` and pipeline stages always resolve an endpoint: `--inference <name>` / stage `inference: <name>` picks one, otherwise `inference.default`. No endpoint -> exit 2 with `"runtime '<rt>' is routed through ~/.along/config.yaml; set inference.default or pass --inference <name>"`. No login fallback exists. `--inference` stays accepted (explicit selection). Runner classes constructed directly (tests, `runner_factory`) are unchanged; enforcement sits at the entry points.
3. **One resolver**: `inference.prepare_launch(runtime: str, name: Optional[str] = None, *, ensure_endpoint: bool = True, host: Optional[hostconfig.HostConfig] = None, env_map: Optional[Mapping[str, str]] = None) -> Tuple[Endpoint, Launch]` = `resolve(name, host=host)` -> `ensure(ep)` only when `ensure_endpoint` -> `runtime_launch(runtime, ep, env_map=env_map)`; raises the existing `InferenceNotConfigured` / `InferenceUnavailable` / `InferenceUnsupported` (and lets `hostconfig.HostConfigError` propagate). When `name is None` and the host config has no `inference.default`, it raises `InferenceNotConfigured` with the Decision 2 message. Callers: ops.py, orchestrator.py, commands/inference.py, acp_probe.py, and Order 21's launcher. `ensure_endpoint=False` is what every dry run passes (REQ-6). `is_routed(runtime: str) -> bool` returns `canonical_runtime_name(runtime) in ROUTED_RUNTIMES`.
4. **Login removal (REQ-3)**: `inference.ROUTING_SCRUB_VARS: FrozenSet[str]` lists provider / login variables (`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CONFIG_DIR`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `CODEX_HOME`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`). `BaseRunner.build_env()` drops them from the host source and from `env_overrides` whenever `self.inference` is set, then applies `Launch.env` / `secret_env`. Codex additionally runs in the isolated `CODEX_HOME` from Order 18, so `~/.codex/auth.json` is not visible. `--base-url` and stage `base_url` are removed (error naming `inference.endpoints`). See "Conflict with Order 18" below for the `CODEX_HOME` override.
5. **`dsh` mapping (REQ-2)**: `RUNTIME_ALIASES["dsh"] = RUNTIME_ALIASES["deepseek"] = "dsh"`, `RUNTIME_API_MAP["dsh"] = "openai-chat"` (DeepSeek's API is OpenAI Chat Completions compatible). `runtime_launch("dsh", ...)` sets `env["DEEPSEEK_BASE_URL"] = <base_url>`, `env["DEEPSEEK_MODEL"] = <model>`, and the key in `secret_env["DEEPSEEK_API_KEY"]` with `secret_refs["DEEPSEEK_API_KEY"] = <source var>` (or `env["DEEPSEEK_API_KEY"] = "local-no-key"` for keyless local servers). Missing `openai-chat` in `endpoint.apis` -> `InferenceUnsupported` -> exit 2. Step A3 verifies the wire API and whether `DEEPSEEK_BASE_URL` expects a `/v1` suffix against the installed `dsh --help` / docs before coding; the map entry changes if `dsh` speaks another API. `DeepSeekHarnessRunner` keeps `supports_base_url = False` and accepts `inference`.
6. **Cloud health**: new optional endpoint key `health_check: false` (default `true`). When false, `health()` is not called and `ensure()` returns the endpoint as is (an `ensure` argv together with `health_check: false` is a validation error with text `inference.endpoints.<name>.health_check: false cannot be combined with ensure.`). Validated in `hostconfig._validate_inference_endpoint()` (line 529) and the host schema (`config/along-host-config.schema.json`, endpoint properties next to `health_path` line 185). The test home `cloud-test` endpoint (Order 16) gets `health_check: false` in Step A5.
7. **Redaction (REQ-6)**: dry-run payloads already mask `secret_env` (`BaseRunner._redact_env_mapping()`, base.py line 266) and transcripts are scrubbed (`_scrub_secret_literals`, line 278). Phase A adds tests for the new paths (dsh key, scrubbed host vars, cloud endpoint) and for run records written by `handoff.create_run_record()` in non-adhoc dry runs.

### Conflict with Order 18 (reported to the operator, default below)
Order 18 (`bug--codex-acp-headless-gaps`, Decision 5) sets `env_overrides["CODEX_HOME"] = <temp home>` inside `CodexRunner.execute_run()`. Decision 4 here scrubs `CODEX_HOME` from `env_overrides`, which would silently drop the isolated home and break Order 18. Default taken (operator may override): the scrub applies to the host source and to the caller-supplied `env_overrides` (stage `env_passthrough`, `--env`), but runner-owned home variables are applied after the scrub. Implementation: `BaseRunner` gains `self._runtime_home_env: Dict[str, str] = {}` (set by `CodexRunner.execute_run()` for `CODEX_HOME` and by Order 20's `PiRunner.execute_run()` for `PI_CODING_AGENT_DIR` instead of writing into `env_overrides`), and `build_env()` applies it after the scrub and before `Launch.env`. If Order 18 has already landed with `env_overrides["CODEX_HOME"]`, Step A2 moves that one assignment to `_runtime_home_env`.

### Interim state between Phase A and Order 20
After Step A1, `pi` is routed but `runtime_launch("pi")` still raises `InferenceUnsupported`, so `along run pi` exits 2 until Order 20 lands. This is expected; tests in A6 assert it and Order 20 flips them.

## Steps

Each step is one commit (`/along-commit`, refs this issue) and leaves the affected tests green.

### Phase A (before the children)

#### Step A1: Shared resolver and mandatory routing (REQ-3, REQ-5, REQ-6)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/commands/inference.py`, `tests/conformance/acp_probe.py`, `tests/support/local_inference.py`, `tests/test_harness_routing.py` (new), `tests/test_runtime_adapters.py`.
- `inference.py`: add `ROUTED_RUNTIMES`, `is_routed()`, `prepare_launch()` (Decision 3) after `runtime_launch()` (line 345); add all three to `__all__` (line 458).
- `ops.py` `handle_run_command()`: replace the block at lines 411-431 with: if `inference_mod.is_routed(target_subcmd)`, call `prepare_launch(target_subcmd, inference_name, ensure_endpoint=not dry_run)` whether or not `--inference` was passed (`inference_name` is `None` without the flag). Error mapping: `HostConfigError` / `InferenceNotConfigured` / `InferenceUnsupported` -> stderr `[Along Error] <exc>`, return 2; `InferenceUnavailable` -> return 1. Non-routed runtimes (`agy`, `generic`) with `--inference` keep today's refusal (exit 2, `has no custom endpoint support`). The `--help` text (lines 372-387, the `--inference` line 384) states that routed runtimes use `inference.default` when `--inference` is omitted.
- `orchestrator.py`: in `_instantiate_stage_runner()` (line 1541) replace `if stage.get("inference"):` (line 1582) by `if stage.get("inference") or (self.runner_factory is None and inference_mod.is_routed(runtime)):` -> `runner_kwargs["inference"] = self._resolve_stage_inference(stage, runtime)`. `_resolve_stage_inference()` (line 1527): `ep_arg = None` when `stage.get("inference")` is falsy or `True`; when `self.dry_run` it calls `prepare_launch(runtime, ep_arg, ensure_endpoint=False, env_map=merged_env)` and does not touch `self._ensured_endpoints`; otherwise it keeps the `_ensured_endpoints` cache and calls `ensure` once per endpoint name. `_unsupported_stage_option()` (line 1592) additionally returns `"Stage '<id>': runtime '<rt>' is routed through ~/.along/config.yaml; set inference.default or set 'inference: <name>' on the stage"` when the runtime is routed, the stage has no `inference`, and `inference.resolve(None)` raises `InferenceNotConfigured`; this runs before any side effect.
- `commands/inference.py` `_handle_env()` (line 235): replace lines 241-267 with `prepare_launch(parsed.runtime, parsed.name, ensure_endpoint=not parsed.no_ensure, host=cfg, env_map=service_config.load_service_env())`, same exit codes as today. The `--runtime` help string (line 46) lists `claude, codex, opencode, pi, dsh`.
- `acp_probe.py` `_prepare_probe_inference()` (line 601): body becomes `return along_inference.prepare_launch(runtime, ep_name, ensure_endpoint=True)`. `tests/support/local_inference.py`: replace its own `resolve -> ensure -> runtime_launch` sequence (if any) with `prepare_launch`.
- Tests in this step (`tests/test_harness_routing.py`, class `TestPrepareLaunch`, hermetic fixture below):
  - `test_prepare_launch_uses_default_endpoint`: `prepare_launch("claude", None, ensure_endpoint=False, host=cfg)` returns the `inference.default` endpoint; `launch.env["ANTHROPIC_BASE_URL"] == ep.base_url`.
  - `test_prepare_launch_without_default_raises`: host config with endpoints but no `default` -> `InferenceNotConfigured`, message contains `set inference.default or pass --inference`.
  - `test_prepare_launch_no_ensure_when_disabled`: `inference.ensure` patched with `side_effect=AssertionError` -> no error with `ensure_endpoint=False`.
  - `test_is_routed_aliases`: `is_routed("claude-code")`, `is_routed("deepseek")` (after A3; in A1 assert only the five canonical names and `not is_routed("agy")`, `not is_routed("generic")`).
  - Class `TestRunEntryRouting`: `test_run_claude_dry_run_uses_default_without_flag` (`handle_run_command(repo, ["claude", "--dry-run", "--adhoc", "--binary", "fake-claude"])` returns 0, payload env shows `ANTHROPIC_BASE_URL` of the default endpoint); `test_run_claude_without_endpoint_exits_2` (no `inference` section -> 2, stderr contains `set inference.default`, `proc` spawn functions patched to raise, never called); `test_run_dry_run_never_ensures` (ensure patched to raise, exit 0).
  - Class `TestPipelineRouting`: `test_dry_run_stage_without_inference_resolves_default_and_never_ensures` (`PipelineOrchestrator` with `dry_run=True`, one `claude` stage, ensure patched to raise); `test_stage_without_endpoint_reported_before_side_effects` (`_unsupported_stage_option()` returns the message).
- Update `tests/test_runtime_adapters.py` `test_cli_run_reachability_for_all_runner_map_keys` (line 194): run it under the hermetic host config fixture so routed keys resolve `inference.default`; assert exit 0 for every key except `pi` (exit 2, `no custom endpoint support yet`, until Order 20). This test encodes behavior this issue changes.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py tests/test_runtime_adapters.py tests/test_inference_cli.py tests/test_pipeline_orchestrator.py tests/test_acp_probe_logger.py -q` green.

#### Step A2: Remove login sources from routed children (REQ-3)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/runner/base.py`, `scripts/alongkit/runner/codex.py` (only if Order 18 put `CODEX_HOME` in `env_overrides`), `scripts/alongkit/runner/opencode.py`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/orchestrator.py`, `tests/test_harness_routing.py`, `tests/test_runtime_adapters.py`, `tests/test_pipeline_orchestrator.py`.
- `inference.py`: `ROUTING_SCRUB_VARS` (Decision 4), exported.
- `base.py` `build_env()` (line 302): when `self.inference is not None`, skip host keys whose upper-case name is in `ROUTING_SCRUB_VARS` in the copy loop (lines 309-312), drop the same keys from `self.env_overrides` before `env.update` (line 321), then apply `self._runtime_home_env` (introduced by Order 18 and already applied after `env_overrides`; this step only keeps that order after the scrub), then `Launch.env` / `secret_env` (unchanged lines 323-329). Without `inference` nothing changes (non-routed `agy`, direct test construction).
- Remove `--base-url`: ops.py lines 299 (`supports_base_url`), 311, 356-357, 385-386 (help line), 407-409, 433-437. A remaining `--base-url` argument returns 2 with stderr `[Along Error] --base-url was removed; declare the endpoint under inference.endpoints in ~/.along/config.yaml and pass --inference <name>.`
- Remove stage `base_url`: orchestrator.py lines 1580-1581; `_unsupported_stage_option()` lines 1612-1621 become: a stage with `base_url` returns `"Stage '<id>': option 'base_url' was removed; declare the endpoint under inference.endpoints and set 'inference: <name>'"`.
- `opencode.py`: delete `supports_base_url` (line 41), the `base_url` constructor parameter (line 66) and `self.base_url` (line 89, which today also reads host `OPENAI_BASE_URL` when not routed), and the `build_env()` override (lines 231-236); `SUPPORTED_STAGE_OPTIONS = frozenset({"inference"})`. `base_url` is not a `BaseRunner` kwarg (only OpenCode has it; verified).
- Tests (`tests/test_harness_routing.py`, class `TestLoginScrub`): `test_routed_env_drops_host_login_vars` (patch `envcfg.load_env_vars` to return `CLAUDE_CODE_OAUTH_TOKEN`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `CODEX_HOME`; `ClaudeRunner(..., inference=launch).build_env()` contains none of them except `ANTHROPIC_API_KEY == ""` set by `Launch`); one such test per routed runner class (`test_scrub_codex`, `test_scrub_opencode`, `test_scrub_dsh`; Pi in Order 20); `test_unrouted_runner_env_unchanged` (no `inference` -> host `OPENAI_API_KEY` still passes for a runner that allow-lists it); `test_runtime_home_env_survives_scrub` (`runner._runtime_home_env = {"CODEX_HOME": tmp}` -> `build_env()["CODEX_HOME"] == tmp`); `test_base_url_flag_removed` (`handle_run_command(repo, ["opencode", "--dry-run", "--base-url", "http://x"])` == 2, stderr contains `inference.endpoints`); `test_stage_base_url_removed` (pipeline validation message).
- Update `tests/test_runtime_adapters.py` (the `--base-url` assertion at lines 209-214 now expects exit 2 and the new message) and `tests/test_pipeline_orchestrator.py` line 705-709 (expects the removal message).
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py tests/test_runtime_adapters.py tests/test_pipeline_orchestrator.py -q` green; `git grep -n "supports_base_url\|--base-url" scripts/` returns only `deepseek.py` `supports_base_url = False` (or nothing if the attribute is dropped everywhere).

#### Step A3: `dsh` routing (REQ-2)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/runner/deepseek.py`, `tests/test_inference.py`, `tests/test_harness_routing.py`.
- First run `dsh --help` (and read its README under the global npm root if present) on the maintainer machine; record in the `runtime_launch` docstring: wire API, whether `DEEPSEEK_BASE_URL` takes `<base_url>` or `<base_url>/v1`, model env / flag. Then add the aliases, the `RUNTIME_API_MAP` entry and the `elif rt == "dsh":` branch (Decision 5) in `runtime_launch()` after the `opencode` branch (line 410). If `dsh` cannot take a custom base URL at all, keep `dsh` refused with `InferenceUnsupported("runtime 'dsh' cannot target a custom endpoint (<reason from dsh --help>)")` and report REQ-2 as blocked upstream; do not fake it.
- `deepseek.py`: add `SUPPORTED_STAGE_OPTIONS = frozenset({"inference"})` next to line 32.
- Tests: `tests/test_inference.py` `test_runtime_launch_dsh_secret_key` (endpoint `api_key: "${DSH_KEY}"`, env_map `{"DSH_KEY": "sk-dsh-1"}` -> `secret_env["DEEPSEEK_API_KEY"] == "sk-dsh-1"`, `"sk-dsh-1" not in repr(launch)`, `env["DEEPSEEK_BASE_URL"]` per the verified form, `env["DEEPSEEK_MODEL"] == ep.model`); `test_runtime_launch_dsh_keyless_placeholder`; `test_runtime_launch_dsh_refuses_without_openai_chat` (`apis: ["anthropic-messages"]` -> `InferenceUnsupported`). `tests/test_harness_routing.py` `test_run_dsh_dry_run_redacts_key` (`handle_run_command(repo, ["dsh", "--dry-run", "--adhoc", "--binary", "fake-dsh"])` stdout contains `<redacted>` and not `sk-dsh-1`); `test_run_dsh_refusal_exit_2`.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference.py tests/test_harness_routing.py tests/test_runtime_adapters.py -q` green.

#### Step A4: Dry run never ensures (REQ-6)
- Implemented inside A1 (`ensure_endpoint=not dry_run` in ops.py, the `self.dry_run` branch in `_resolve_stage_inference()`). This step adds only the run-record test: `tests/test_harness_routing.py` `test_non_adhoc_dry_run_record_redacts_secrets` (bound temp repo with an issue, `handle_run_command(repo, ["claude", "--dry-run", "--issue", "<slug>", ...])` with a secret endpoint key; read the record written by `handoff.create_run_record()` and assert the key value is absent and `<redacted>` present). acp_probe has no dry run and keeps ensuring.
- **Done check**: the test passes; commit together with A3 if A3 is small.

#### Step A5: Cloud endpoints (`health_check: false`)
- **Files**: `scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`, `scripts/alongkit/inference.py`, `scripts/alongkit/commands/inference.py`, `tests/along-home/config.yaml` (one key on `cloud-test`), `tests/test_hostconfig.py`, `tests/test_inference.py`.
- `Endpoint` (inference.py line 71) gains `health_check: bool = True`; `_endpoint_from_raw()` (line 136) reads it (`bool`, default `True`). `ensure()` (line 276): first statement `if not endpoint.health_check: return endpoint`. `hostconfig._validate_inference_endpoint()` (line 529): `health_check` must be a bool; `health_check: false` with a non-empty `ensure` appends the Decision 6 error. Schema: `"health_check": {"type": "boolean"}`. `commands/inference.py` `_endpoint_payload()` (line 97) adds `"health_check": ep.health_check`; `show --health` prints `skipped (health_check: false)` instead of probing.
- Tests: `tests/test_hostconfig.py` `test_health_check_must_be_bool`, `test_health_check_false_with_ensure_is_error`; `tests/test_inference.py` `test_ensure_skips_probe_when_health_check_false` (`inference.health` patched with `side_effect=AssertionError`; `ensure(ep)` returns `ep`); `test_harness_routing.py` `test_cloud_endpoint_launch_built_without_health_request`.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hostconfig.py tests/test_inference.py tests/test_inference_cli.py tests/test_harness_routing.py tests/test_along_home_config.py -q` green.

#### Step A6: Hermetic fixture and sweep for Phase A
- **Files**: `tests/test_harness_routing.py`.
- Shared fixture (module level, used by every class above): `setUp` calls `home = hermetic.along_home(self)` (Order 10 helper, sets `ALONG_HOME` to a temp dir and restores it), writes `<home>/config.yaml` with two endpoints and `inference.default: local-a`:
  - `local-a`: `base_url: http://127.0.0.1:9`, `model: m-local`, `context: 8192`, `apis: [anthropic-messages, openai-responses, openai-chat]`;
  - `cloud-b`: `base_url: https://cloud.invalid`, `model: m-cloud`, `context: 65536`, `apis: [openai-chat, anthropic-messages]`, `api_key: "${CLOUD_KEY}"`, `health_check: false`;
  - and `<home>/.env` with `CLOUD_KEY=sk-cloud-test-123`. `inference.health` is patched to return `True`; no socket is opened. A temp repo comes from `hermetic.temp_dir(self)`. Never the real `~/.along` or this repo's `.along/`.
- Additional assertion: `test_agy_not_routed` (`handle_run_command(repo, ["agy", "--dry-run", ...])` payload has no inference env and no error about `inference.default`).
- **Done check**: full Phase A set: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py tests/test_inference.py tests/test_inference_cli.py tests/test_runtime_adapters.py tests/test_pipeline_orchestrator.py tests/test_hostconfig.py tests/test_acp_probe_logger.py -q` green. Phase A is done; hand over to Order 20.

### Phase B (after Order 20 and Order 21)

#### Step B1: One normative text in the docs (REQ-7)
- **Files**: `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`, `docs/topic--autonomous-environment.md`, `tests/test_docs.py`.
- Check `doc-manual-lock` (none of these files carries `write_policy: manual` today; re-check front matter) and `doc-routing-compliance`. Insert the same "Routing rule" block verbatim in `topic--local-inference.md`, `topic--multi-runtime-orchestration.md` and `topic--cli-reference.md`, delimited by `<!-- along:routing-rule:start -->` / `<!-- along:routing-rule:end -->`. The block holds the five numbered points of the ticket's "Routing rule (normative)" section, plus: the scope sentence (applies only to harness processes Along starts: `along run`, orchestrator stages, daemon and pipelines, `along inference launch`; a harness the operator opens under their own login is not affected) and the selection order (stage `inference:` / `--inference <name>` -> `inference.default` -> exit 2). Update the runtime table in `topic--local-inference.md` (lines 80-88: five harnesses, wire APIs, env, `health_check`), remove every `--base-url` mention, document `along inference launch` (from Order 21) in `topic--cli-reference.md`. Run `along kb-sync`.
- Test: `tests/test_docs.py` `test_routing_rule_block_identical`: extracts the text between the markers from the three files and asserts all three are equal and non-empty, and that it contains `agy`.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docs.py -q` green; `python scripts/along_kb_sync.py --check` clean.

#### Step B2: End-to-end acceptance
- On the maintainer's Windows host with the local llama.cpp endpoint: `along run <rt> --adhoc -p "Reply with OK"` for claude, codex, opencode, pi, dsh (no `--inference`; default endpoint) and `along inference launch <rt>` smoke for each. Record the result (runtime, exit code, endpoint) in the session log. Cloud live runs wait for a cloud endpoint with a key (Decision Q3); hermetic cloud tests from A5/A6 cover the rest.
- **Done check**: five headless runs exit 0 with an answer; five interactive launches open in `cwd`.

## Commands (in order)
1. Per step: the step's done-check command; expected: all listed tests pass, no test touches the real `~/.along`.
2. After A6: `python .along/scripts/test.py -q`; expected green (failures that also fail at HEAD are filed, not fixed here).
3. `along lint scripts/alongkit tests docs .along/ISSUES/feat--harness-config-only-routing` ; expected: no findings.
4. `along sanitize`; expected: no typography findings.
5. After B1: `python scripts/along_kb_sync.py --check`; expected clean.
6. Opt-in live (Order 16 test home): `ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_inference_integration.py -q`; expected green or skipped without a server.

## Verification Plan
- Phase A: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py tests/test_inference.py tests/test_inference_cli.py tests/test_runtime_adapters.py tests/test_pipeline_orchestrator.py tests/test_hostconfig.py tests/test_acp_probe_logger.py -q`
- Phase B: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docs.py -q`, then `python .along/scripts/test.py -q`.
- Opt-in live: `ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_inference_integration.py -q` (test home from Order 16).
- `along lint`, `along sanitize`, `python scripts/along_kb_sync.py --check`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 Pi via run-scoped `PI_CODING_AGENT_DIR/models.json` | child feat--pi-custom-endpoint-support (Order 20); B2 |
| REQ-2 `dsh` mapping and wire-API refusal | A3 |
| REQ-3 config as the only inference source; login paths removed | A1, A2 (Codex home: Order 18) |
| REQ-4 interactive launch for all five harnesses | child feat--interactive-harness-inference-launch (Order 21); B2 |
| REQ-5 no endpoint -> non-zero, no login fallback | A1 |
| REQ-6 dry run never ensures; secrets redacted | A1, A3, A4 |
| REQ-7 rule written in the docs in the same words, `agy` exception | B1 |

## Definition of done
- [ ] AC1 / REQ-2, REQ-3, REQ-5, REQ-6: Steps A1-A6 merged; `tests/test_harness_routing.py` and the updated tests green in the default (hermetic, no network) run.
- [ ] AC1 / REQ-1, REQ-4: Order 20 and Order 21 closed (their own Definitions of done).
- [ ] AC1 / REQ-7: B1 merged, `test_routing_rule_block_identical` green.
- [ ] AC2: B2 done on Windows with the local endpoint for claude, codex, opencode, pi, dsh; live cloud runs listed as pending until a cloud endpoint with a key exists.
- [ ] AC3: docs state the rule, the scope sentence and the `agy` exception, and match the code (`--base-url` gone, `health_check` documented).
- [ ] AC4: `along lint`, `along sanitize` clean; `python .along/scripts/test.py -q` green.
- [ ] `along wrap feat--harness-config-only-routing` run last, after both children.

## Risks & Edge Cases
- **Behavior change for users who run `along run claude` on a subscription**: after Phase A that exits 2 until `inference.default` is set. This is the ticket's rule; the error text says exactly what to add. `agy` is the documented exception.
- **Pipelines with `base_url` stages** fail validation after A2; the message names the replacement (`inference: <name>`).
- **`dsh` wire API unverified**: A3 verifies before coding; if `dsh` cannot take a custom base URL at all, `dsh` is refused with `InferenceUnsupported` and REQ-2 is reported as blocked upstream rather than faked.
- **Scrub list completeness**: new provider login variables appear over time; the list lives in one constant with a test per runtime.
- **`health_check: false` hides a dead cloud endpoint** until the first request; the harness error is surfaced verbatim (with secrets scrubbed).
- **Stage without runtime**: `_instantiate_stage_runner()` leaves `runtime == ""` when no factory is injected and preflight passes; `is_routed("")` is false, so such a stage is not routed. The configured default runtime (`along config set --runtime`) is resolved by the existing preflight path; do not add a second default here.

## Decisions taken
- **Q1 (overlap with the two siblings)**: parent + two children; the children land between Phase A and Phase B and the parent closes last. (default, operator may override)
- **Q2 (command surface for REQ-4)**: `along inference launch <runtime> [<endpoint>] [--dry-run] [--model] [-- <args>]` (implemented in Order 21), not five top-level `along <harness>` commands. REQ-4 is read with that syntax. (default, operator may override)
- **Q3 (live cloud testing)**: hermetic mock endpoints in the default run; opt-in live cloud runs use the `cloud-test` endpoint of `tests/along-home/` with `ALONG_TEST_CLOUD_API_KEY` in `tests/along-home/.env`; the operator's `~/.along/config.yaml` is used only for manual Step B2 runs. (default, operator may override)
- **Q4 (`along env` config propagation)**: DECIDED 2026-12-18 by the operator: debt--docker-config-and-env-file (Order 17b). Out of scope here.
- **Q5 (`--base-url`)**: removed (and stage `base_url`), not mapped onto a synthetic endpoint; the error names `inference.endpoints`. (default, operator may override)
- **Q6 (cloud health)**: `health_check: false` per endpoint. (default, operator may override)
- **CODEX_HOME vs scrub**: runner-owned home vars via `_runtime_home_env`, applied after the scrub (see "Conflict with Order 18"). (default, operator may override)
- **Operator decisions (2026-12-18), binding**:
  - Scope of the routing rule: only harness processes Along itself starts (`along run`, orchestrator stages, daemon and pipelines, `along inference launch`). An operator who opens a harness on their own machine under their own login is not affected; Along only installs hooks and gates there. Phase B docs state this.
  - Endpoint names are free-form: `inference.endpoints` is a mapping with any names; `inference.default` is only a pointer. Selection: stage `inference:` / `--inference <name>` -> `inference.default` -> exit 2 with a hint. No fixed names such as `local` / `cloud` in code or docs (test endpoint names are just names).
  - Default runtime: stage / role / `--runtime` -> configured default runtime (`defaults.runtime`, `along config set --runtime`); no built-in "main" runtime, no implicit fallback.
  - One config pair per level (`config.yaml` + `.env`); this plan reads only the host pair through `hostconfig` and the test pair through the test home.

## Do not
- Do not edit files owned by other tickets beyond the lines named here: `runtime_home.py` and the Codex home logic belong to Order 18; Pi files to Order 20; `along inference launch` to Order 21; Docker / `along env` to Order 17b.
- Do not add per-harness login fallbacks, `*_env` keys, `${env:VAR}` syntax, or fixed endpoint names.
- Do not route `agy` / `antigravity` or `generic`.
- Do not read `.along/config.json` or add repo config keys (repo policy goes through `repoconfig.load_repo_config()` only, and this plan needs none).
- Do not touch the real `~/.along`, `~/.codex`, `~/.pi`, `~/.claude` in tests; use `hermetic.along_home(self)` and temp dirs.
- Do not hand-edit projections (`ISSUES.md`, `docs/INDEX.md`); run the sync engines.
- Do not edit or delete tests to make them pass except the ones named above whose asserted behavior this issue changes (`--base-url`, unrouted `along run`, stage `base_url`).
- Do not run `along plan approve` or commit Phase B before Orders 20 and 21 are closed.
