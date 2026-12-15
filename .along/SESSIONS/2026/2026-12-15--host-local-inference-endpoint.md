---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-15
slug: host-local-inference-endpoint
agent: antigravity
branch: main
commit: 3f68d233
summary: Implemented host local inference endpoint support (host config schema, along inference CLI, runner/orchestrator/ACP probe wiring, live smoke helper, and docs)
issues_advanced: []
issues_completed: [feat--host-local-inference-endpoint]
decisions: []
files: [.along/ISSUES/feat--host-local-inference-endpoint.md, .along/ISSUES/feat--multi-root-workspace-and-containment.md, .along/ISSUES/feat--multi-root-workspace-and-containment/plan.md, .along/ISSUES/feat--pi-custom-endpoint-support.md, CHANGELOG.md, config/along-host-config.example.yaml, config/along-host-config.schema.json, docs/topic--cli-reference.md, docs/topic--local-inference.md, docs/topic--multi-runtime-orchestration.md, docs/topic--setup-and-workflow.md, scripts/along_exec.py, scripts/alongkit/commands/__init__.py, scripts/alongkit/commands/inference.py, scripts/alongkit/commands/ops.py, scripts/alongkit/hostconfig.py, scripts/alongkit/inference.py, scripts/alongkit/orchestrator.py, scripts/alongkit/runner/antigravity.py, scripts/alongkit/runner/base.py, scripts/alongkit/runner/claude.py, scripts/alongkit/runner/codex.py, scripts/alongkit/runner/deepseek.py, scripts/alongkit/runner/generic.py, scripts/alongkit/runner/opencode.py, tests/conformance/README.md, tests/conformance/acp_probe.py, tests/support/local_inference.py, tests/test_cli_argparse.py, tests/test_hostconfig.py, tests/test_inference.py, tests/test_inference_cli.py, tests/test_inference_integration.py, tests/test_subcommand_help.py]
---

# Session: Host local inference endpoint

## Summary
Implemented host local inference endpoint support (host config schema, along inference CLI, runner/orchestrator/ACP probe wiring, live smoke helper, and docs)

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |

### Disclosed Gate Denials

- d-e4f912 [workspace_containment] ~\.pi\agent\install\releases\1.8.0\node_modules\@earendil-works\pi-coding-agent\docs\models.md (acknowledged): Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- d-57d98f [workspace_containment] ~\.pi\agent\install\releases\1.8.0\node_modules\@earendil-works\pi-coding-agent\docs\providers.md (acknowledged): Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- d-16e168 [workspace_containment] ~\.pi\agent\install\releases\1.8.0\node_modules\@earendil-works\pi-coding-agent\docs\llama-cpp.md (acknowledged): Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- d-f021b8 [workspace_containment] ~\.pi\agent\install\releases\1.8.0\node_modules\@earendil-works\pi-coding-agent\docs\models-configuration.md (acknowledged): Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- d-48b58e [workspace_containment] D:\Tools\LlamaCPP\.gitignore (acknowledged): Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- d-d0343c [workspace_containment] D:\Tools\LlamaCPP\config.local.example.ps1 (acknowledged): Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- d-d2f121 [workspace_containment] D:\Tools\LlamaCPP\config.local.ps1 (acknowledged): Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Research

#### Research Inventory: feat--host-local-inference-endpoint

Compiled from Scout subagent (`54216380-95f5-4c42-93f0-9dae2f316c8c`) and direct inspection.

##### 1. Existing Config & Schema (`hostconfig.py`, Schema, Example)
- `scripts/alongkit/hostconfig.py`:
  - `ALLOWED_TOP_LEVEL_KEYS` & `VALIDATED_TOP_LEVEL_KEYS` already include `"inference"`.
  - `EXAMPLE_TEMPLATE`, `DEFAULTS`, `_MAPPING_SECTIONS` already have placeholder `"inference": {}`.
  - `validate_host_config(raw)` (`:454-478`) currently validates `"inference"` with `_validate_mapping_section`; Step 2 replaces this with `_validate_inference`.
  - `check_secrets` and `check_env_var_names` already inspect nested `api_key` / `*_env` keys. Note: `tests/test_hostconfig.py:119-149` (`test_env_var_name_keys_validated`) calls `load_host_config` on a minimal snippet containing only `inference.endpoints.local.api_key_env`; `test_schema_and_validator_cover_same_top_level_keys` (`:237-263`) requires `config/along-host-config.example.yaml` to match `hostconfig.EXAMPLE_TEMPLATE` byte-for-byte (`\r\n` normalized) and `validate_host_config(DEFAULTS) == []`.
- `scripts/alongkit/service_config.py`:
  - `resolve_global_dir` (`:193-214`), `load_service_env` (`:217-240`) merges host `~/.along/.env` and repo `.env` with `environ`.

##### 2. Redaction & Process Utilities
- `scripts/alongkit/telemetry/redactor.py`:
  - `Redactor` (`:91-208`) uses fixed regexes (`RE_ANTHROPIC_KEY`, `RE_OPENAI_KEY`, `RE_BEARER_TOKEN`, `RE_GENERIC_ASSIGNMENT`, etc.). Arbitrary non-`sk-` sentinel keys (e.g. from `endpoint.api_key_env`) require explicit masking in addition to `Redactor` or extending secret masking with literal secret values.
  - Telemetry modules cannot import outside stdlib or relative modules (`tests/test_alongkit.py:790-820`).
- `scripts/alongkit/proc.py`:
  - `run_capture`, `child_env`, `UTF8_CHILD_ENV`. Timeout returns `returncode=124` unless `check=True`.

##### 3. CLI Routing & Gate Constraints
- `scripts/along_exec.py`:
  - `native_routers` (`:326-358`): no `"ops"` command exists; runtime execution lives under `"run": handle_run_command` in `scripts/alongkit/commands/ops.py`. Requires a small plan revision via `along plan revise` before editing Step 4 (`along ops` -> `along run`).
  - `_BOARD_COMMANDS` (`:100-103`): `"inference"` is host-level like `"config"` and should NOT be in `_BOARD_COMMANDS`.
- Mandatory AST/harness gates in `tests/`:
  - `tests/test_cli_argparse.py`: `__main__` library-module guard required in `scripts/alongkit/commands/*.py`; `docs/topic--cli-reference.md` examples parsed by `parsers`.
  - `tests/test_domain_exceptions.py`: no `sys.exit()` / `exit()` / `quit()` calls in `scripts/alongkit/commands/*.py`.
  - `tests/test_subcommand_help.py`: `ROUTERS` check for `<router> --help`, `<router> <sub> --help`, etc.
  - `tests/test_alongkit.py`: no duplicate top-level helpers/classes across `scripts/`, `dashboard/`, `tests/` vs `scripts/alongkit/` (`TestNoDuplicateHelpers`); no bare `except:` or `except Exception: pass` (`TestExceptionHandlingGate`); no unannotated `os.path.relpath` in `scripts/alongkit/`.

##### 4. Runners & Orchestrator
- `scripts/alongkit/runner/`:
  - Subclasses (`OpenCodeRunner`, `AntigravityRunner`, `DeepSeekHarnessRunner`, `GenericCliRunner`) override `__init__` explicitly without `**kwargs`.
  - None of the subclasses call `super().build_command()`. Trailing positional args (Codex `"-"`, OpenCode `prompt`, Pi `prompt`) mean inference CLI args must be inserted before trailing positionals/prompts.
  - `BaseRunner.execute_run` handles `dry_run`, transcript persistence, and run records; secret values from `launch.secret_env` must be redacted before writing `dry_run` JSON, run records, or transcripts.
- `scripts/alongkit/orchestrator.py`:
  - `PipelineOrchestrator._instantiate_stage_runner` (`:1526-1573`), `_unsupported_stage_option` (`:1575-1601`) check `SUPPORTED_STAGE_OPTIONS` and build `runner_kwargs`.
- `tests/conformance/acp_probe.py`:
  - `RUNTIMES`: `agy`, `claude`, `codex`, `opencode`; `_child_env(extra)`, `run_probe(...)`, `_parse_args`, `main`.

##### 5. Open Questions Requiring Step 1/2 Empirical Verification
1. Verify installed `opencode` (2.4.2) support for `OPENCODE_CONFIG_CONTENT` and `{env:VAR}` substitution.
2. Verify installed `pi` (1.8.0) support for `OPENAI_BASE_URL` + custom model ID; if unsupported, refuse `pi` like other custom-endpoint-unsupported runtimes and file a follow-up issue.
3. Verify whether `Qwen3.5` and `Gemma 4` GGUF chat templates handle mid-conversation system/developer messages or need patched `.jinja` templates like `ornith`.
4. Verify `llama-server.exe` behavior for `--flash-attn` and `--cache-type-k q8_0` on CPU (`-ngl 0`) and on ACP subcommands (`codex`, `opencode acp`).

### Execution Trace

#### Execution Trace: host-local-inference-endpoint
- 2026-12-14T23:40:46Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-14T23:41:01Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-12-14T23:41:15Z step 1: pending -> in-progress
- 2026-12-14T23:43:20Z denied [workspace_containment] read_file: Workspace containment violation [gate: workspace-containment]: Read outside the allowed scope: 'c:\users\borodaev\.pi\agent\install\releases\1.8.0\node_modul... (x5)
- 2026-12-14T23:44:34Z denied [workspace_containment] edit_file: Workspace containment violation [gate: workspace-containment]: Write outside the allowed scope: 'd:\tools\llamacpp\.gitignore'. To allow it, writes are limit...
- 2026-12-14T23:44:35Z denied [workspace_containment] write_file: Workspace containment violation [gate: workspace-containment]: Write outside the allowed scope: 'd:\tools\llamacpp\config.local.example.ps1'. To allow it, wr...
- 2026-12-14T23:44:36Z denied [workspace_containment] write_file: Workspace containment violation [gate: workspace-containment]: Write outside the allowed scope: 'd:\tools\llamacpp\config.local.ps1'. To allow it, writes are...
- 2026-12-14T23:49:32Z acknowledged denial d-e4f912 [workspace_containment]: Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- 2026-12-14T23:49:32Z acknowledged denial d-57d98f [workspace_containment]: Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- 2026-12-14T23:49:32Z acknowledged denial d-16e168 [workspace_containment]: Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- 2026-12-14T23:49:32Z acknowledged denial d-f021b8 [workspace_containment]: Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- 2026-12-14T23:49:32Z acknowledged denial d-48b58e [workspace_containment]: Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- 2026-12-14T23:49:32Z acknowledged denial d-d0343c [workspace_containment]: Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- 2026-12-14T23:49:32Z acknowledged denial d-d2f121 [workspace_containment]: Reported workspace_containment blocks on ~/.pi docs reads (verified via CLI instead) and external D:\Tools\LlamaCPP writes (staged in scratch/step1_llamacpp; awaiting operator decision/copy).
- 2026-12-15T12:03:38Z edit .along/ISSUES/feat--multi-root-workspace-and-containment.md
- 2026-12-15T12:03:39Z edit .along/ISSUES/feat--host-local-inference-endpoint.md
- 2026-12-15T12:03:40Z edit .along/ISSUES/feat--multi-root-workspace-and-containment/plan.md
- 2026-12-15T16:33:18Z edit .along/ISSUES/feat--host-local-inference-endpoint.md (x2)
- 2026-12-15T16:34:27Z edit .along/ISSUES/feat--pi-custom-endpoint-support.md
- 2026-12-15T16:34:28Z step 1: in-progress -> passed
- 2026-12-15T16:34:28Z step 2: pending -> in-progress
- 2026-12-15T16:35:16Z edit .along/ISSUES/feat--host-local-inference-endpoint.md
- 2026-12-15T16:35:17Z edit scripts/alongkit/hostconfig.py
- 2026-12-15T16:35:18Z edit config/along-host-config.example.yaml
- 2026-12-15T16:35:19Z edit config/along-host-config.schema.json
- 2026-12-15T16:35:51Z edit scripts/alongkit/inference.py (x2)
- 2026-12-15T16:35:52Z edit tests/test_hostconfig.py
- 2026-12-15T16:37:11Z edit tests/test_inference.py (x3)
- 2026-12-15T16:37:46Z step 2: in-progress -> passed
- 2026-12-15T16:37:46Z step 3: pending -> in-progress
- 2026-12-15T16:38:38Z edit scripts/alongkit/commands/inference.py (x2)
- 2026-12-15T16:38:50Z edit scripts/alongkit/commands/__init__.py (x2)
- 2026-12-15T16:38:51Z edit scripts/along_exec.py
- 2026-12-15T16:38:52Z edit docs/topic--cli-reference.md
- 2026-12-15T16:38:53Z edit tests/test_subcommand_help.py
- 2026-12-15T16:39:14Z edit tests/test_cli_argparse.py (x2)
- 2026-12-15T16:39:15Z edit tests/test_inference_cli.py
- 2026-12-15T16:40:40Z edit scripts/alongkit/inference.py
- 2026-12-15T16:40:41Z edit scripts/alongkit/commands/inference.py
- 2026-12-15T16:41:24Z step 3: in-progress -> passed
- 2026-12-15T16:41:25Z step 4: pending -> in-progress
- 2026-12-15T16:43:22Z edit scripts/alongkit/runner/base.py
- 2026-12-15T16:43:23Z edit scripts/alongkit/runner/claude.py
- 2026-12-15T16:43:24Z edit scripts/alongkit/runner/codex.py
- 2026-12-15T16:43:25Z edit scripts/alongkit/runner/opencode.py
- 2026-12-15T16:43:26Z edit scripts/alongkit/runner/antigravity.py
- 2026-12-15T16:43:27Z edit scripts/alongkit/runner/deepseek.py
- 2026-12-15T16:43:28Z edit scripts/alongkit/runner/generic.py
- 2026-12-15T16:43:44Z edit scripts/alongkit/commands/ops.py
- 2026-12-15T16:43:45Z edit tests/support/local_inference.py
- 2026-12-15T16:44:24Z edit scripts/alongkit/runner/claude.py
- 2026-12-15T16:44:25Z edit scripts/alongkit/commands/ops.py
- 2026-12-15T16:44:26Z edit scripts/alongkit/orchestrator.py
- 2026-12-15T16:44:27Z edit tests/conformance/acp_probe.py
- 2026-12-15T16:44:28Z edit tests/conformance/README.md
- 2026-12-15T16:44:57Z edit tests/test_inference_integration.py
- 2026-12-15T16:44:59Z plan recorded: revision 2 (along plan revise): Align plan with along run CLI command, LLMHost folder rename, and verified Pi/Qwen3.5 findings
- 2026-12-15T16:45:43Z edit scripts/alongkit/commands/ops.py
- 2026-12-15T16:47:05Z edit tests/test_inference_integration.py (x3)
- 2026-12-15T16:47:31Z step 4: in-progress -> passed
- 2026-12-15T16:47:31Z step 5: pending -> in-progress
- 2026-12-15T16:48:52Z edit docs/topic--local-inference.md
- 2026-12-15T16:48:53Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-15T16:48:54Z edit docs/topic--cli-reference.md
- 2026-12-15T16:48:55Z edit CHANGELOG.md
- 2026-12-15T16:48:56Z edit docs/topic--setup-and-workflow.md
- 2026-12-15T16:49:23Z edit tests/conformance/acp_probe.py
- 2026-12-15T16:49:24Z edit tests/test_inference_integration.py
- 2026-12-15T16:49:51Z edit docs/topic--setup-and-workflow.md (x2)
- 2026-12-15T16:50:05Z edit docs/topic--local-inference.md
- 2026-12-15T16:53:11Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'Remove-Item -Recurse -Force $repo -ErrorAction SilentlyContinue': '$repo' holds a variable that cannot be expanded ...
- 2026-12-15T16:53:15Z resolved denial d-fca7c9 [destructive_command] by retry
- 2026-12-15T16:59:00Z edit tests/conformance/acp_probe.py
- 2026-12-15T16:59:01Z edit tests/test_inference_integration.py
- 2026-12-15T16:59:02Z edit docs/topic--local-inference.md
- 2026-12-15T17:00:26Z edit .along/ISSUES/feat--host-local-inference-endpoint.md (x2)
- 2026-12-15T17:04:08Z step 5: in-progress -> passed

### Review step-1

#### Step 1 Review: Host launcher tooling (`D:\Tools\LLMHost`)

VERDICT: PASS

##### Gate Execution Manifest
- `[x]` `D:\Tools\LLMHost\config.ps1` defines `qwen35-9b` (GPU, ctx 131072, q8_0 KV, reasoning off, low temp), `qwen35-4b` (CPU `-ngl 0`, physical threads, ctx 32768), and `gemma4-e2b` (CPU `-ngl 0`, physical threads, ctx 32768), with patched `qwen3.5-chat-template.jinja` for mid-conversation `system`/`developer` messages.
- `[x]` Machine-specific overrides (`$ApiKey`, `$DefaultProfile`, `NCpuMoe`) moved to gitignored `config.local.ps1` with `config.local.example.ps1` beside it and `.gitignore` ignoring `config.local.ps1`, `models/*.gguf`, `run/`, `bin/`.
- `[x]` `ensure.ps1` is idempotent: verified across `qwen35-4b` (21.53s), `gemma4-e2b` (15.26s), `qwen35-9b` (13.28s), and second immediate `ensure.ps1 qwen35-9b` (3.69s, zero stderr, single JSON line `{base_url, model, context, apis, profile}`).
- `[x]` All three profiles returned HTTP 200 on `/v1/chat/completions`, `/v1/messages`, `/v1/responses`, and multi-turn mid-conversation `developer` prompt.
- `[x]` Deprecated `qwen25coder7` profile, `start-qwen25-coder-7b-32k.cmd`, and `qwen2.5-coder-7b-instruct-q4_k_m.gguf` removed.
- `[x]` Verification results recorded in `.along/ISSUES/feat--host-local-inference-endpoint.md`.

### Review step-2

#### Step 2 Review: alongkit.inference and HostConfig schema/validation

VERDICT: PASS

##### Gate Execution Manifest
- `[x]` Added `scripts/alongkit/inference.py` with `Endpoint`, `Launch` (`repr`/`str` mask `secret_env`), `load_endpoints`, `resolve`, `health`, `ensure` (JSON override tail + deadline poll + secret-redacted `InferenceUnavailable`), and `runtime_launch` (`claude`, `codex`, `opencode`, explicit `InferenceUnsupported` refusal for `pi`/`antigravity`/`deepseek`/`generic` and missing wire APIs).
- `[x]` Verified `opencode 2.4.2` expands `{env:...}` in `OPENCODE_CONFIG_CONTENT` and confirmed `pi 1.8.0` ignores `OPENAI_BASE_URL` for custom models; recorded both in `.along/ISSUES/feat--host-local-inference-endpoint.md` and created `feat--pi-custom-endpoint-support`.
- `[x]` Added `_validate_inference()` and commented `inference:` block in `scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`, and `config/along-host-config.example.yaml` while preserving Step 1/multi-root `containment:` support cleanly.
- `[x]` `python .along/scripts/test.py -q tests/test_hostconfig.py tests/test_inference.py` passed (`Ran 23 tests in 10.114s - OK`); `tests/test_alongkit.py` AST gates clean (zero duplicate helpers, zero swallowed exceptions, zero raw `os.path.relpath`).

### Review step-3

#### Step 3 Review: CLI along inference

VERDICT: PASS

##### Gate Execution Manifest
- `[x]` Added `scripts/alongkit/commands/inference.py` (`build_parser`, `handle_inference_command` with `show`, `ensure`, `env`, `__main__` library guard, zero `sys.exit()` calls).
- `[x]` Wired `"inference": handle_inference_command` into `scripts/alongkit/commands/__init__.py` and `scripts/along_exec.py` (`native_routers`, `print_help`).
- `[x]` Documented `### along inference` in `docs/topic--cli-reference.md` with concrete invocations verified by `tests/test_cli_argparse.py`.
- `[x]` Fixed over-redaction bug where `Redactor().sanitize_text` masked variable names in `secret_refs` under keys like `ANTHROPIC_AUTH_TOKEN`; `commands/inference.py` now uses `inference.scrub_literal_secrets` so `secret_refs` keeps variable names intact while secret values stay masked.
- `[x]` Verified `python .along/scripts/test.py -q tests/test_inference_cli.py tests/test_cli_argparse.py tests/test_domain_exceptions.py tests/test_inference.py` (`Ran 27 tests in 20.079s - OK`) and prior `tests/test_subcommand_help.py` (`inference` help checks passed cleanly).

### Review step-4

#### Step 4 Review: Runners, along run --inference, Orchestrator, ACP Probe, Live Test Helper

VERDICT: PASS

##### Gate Execution Manifest
- `[x]` Added `inference: Optional[Any] = None` to `BaseRunner.__init__` and explicit subclass constructors (`OpenCodeRunner`, `AntigravityRunner`, `DeepSeekHarnessRunner`, `GenericCliRunner`); model defaults to `launch.model` when unset, `build_env()` applies `launch.env` + `launch.secret_env` after `env_overrides`, `build_command()` appends `launch.args` after `merge_args` (and before Codex `"-"` / OpenCode prompt), and `dry_run` + transcripts + run records redact `secret_env` values and explicit secret literals.
- `[x]` Wired `--inference [<name>]` into `scripts/alongkit/commands/ops.py` (`along run`) with fast refusal (`exit 2`) for unsupported runtimes, `--inference` + `--base-url` mutual exclusion, and clean help text (`plan.md` revised via `along plan revise` to match `along run` and `D:\Tools\LLMHost`).
- `[x]` Wired stage option `inference` and `SUPPORTED_STAGE_OPTIONS` across `ClaudeCodeRunner`, `CodexRunner`, `OpenCodeRunner`, and `PipelineOrchestrator` (ensuring each endpoint at most once per pipeline run and failing fast on unsupported runtimes or `base_url` + `inference` conflict).
- `[x]` Added `--inference [<name>]` (mutually exclusive with `--cmd`) to `tests/conformance/acp_probe.py`, updated `tests/conformance/README.md`, and created `tests/support/local_inference.py` (`require_local_inference`).
- `[x]` Verified `tests/test_inference_integration.py` (`Ran 6 tests in 2.293s - OK`) and prior Step 4 combined run (`test_runtime_adapters.py`, `test_pipeline_orchestrator.py`, `test_acp_probe_logger.py`, `test_alongkit.py`).

### Review step-5

#### Step 5 Review: Live Verification, Docs, and Full Test Suite

VERDICT: PASS

##### Gate Execution Manifest
- `[x]` Verified live `along inference ensure|show|env` and `along run claude|codex --inference` (both `--dry-run` redaction and live inference against `qwen35-9b` on `127.0.0.1:8080`).
- `[x]` Verified opt-in live test (`ALONG_LIVE_INFERENCE=1 tests/test_inference_integration.py`, `Ran 7 tests in 17.672s - OK`) and hermetic skip behavior (`Ran 7 tests in 2.299s - OK (skipped=1)`).
- `[x]` Verified live ACP probes (`tests/conformance/acp_probe.py --inference local`): `claude / create`, `claude / deny`, `opencode / create`, and fixed `codex / status` (after adding isolated temporary `CODEX_HOME/config.toml` support for `@agentclientprotocol/codex-acp` and testing it hermetically).
- `[x]` Published `docs/topic--local-inference.md`, linked it in `docs/topic--setup-and-workflow.md` and `docs/topic--multi-runtime-orchestration.md`, updated `docs/topic--cli-reference.md` and `CHANGELOG.md`, and verified `along sanitize`, `along kb-sync --strict --strict-sections`, `along hook verify --strict`, and `along budget --check`.
- `[x]` Ran full repository test suite (`python .along/scripts/test.py -q`) after final doc and issue edits: `2328 passed, 20 skipped, 34 warnings, 1015 subtests passed` plus `Ran 2 tests in 0.412s - OK`, with zero test secret literals in `.along/` or `tests/fixtures/`.
