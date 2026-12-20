---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-20
slug: harness-config-only-routing
agent: antigravity
branch: main
commit: 539c81ca
summary: 'Completed Phase B: normative routing-rule parity across runtime docs, fixed dsh 0.2.2-rc.5 Cordis --patch routing and output parsing, verified all 5 headless harnesses live against local qwen35-9b, passed ALONG_LIVE_INFERENCE=1 integration tests and bounded interactive launch smoke.'
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [feat--harness-config-only-routing]
decisions: []
files: [.along/ISSUES/feat--harness-config-only-routing.md, .along/ISSUES/feat--harness-config-only-routing/plan.md, config/along-host-config.schema.json, docs/topic--autonomous-environment.md, docs/topic--cli-reference.md, docs/topic--local-inference.md, docs/topic--multi-runtime-orchestration.md, scripts/alongkit/commands/inference.py, scripts/alongkit/commands/ops.py, scripts/alongkit/hostconfig.py, scripts/alongkit/inference.py, scripts/alongkit/orchestrator.py, scripts/alongkit/runner/base.py, scripts/alongkit/runner/deepseek.py, scripts/alongkit/runner/opencode.py, scripts/alongkit/runtime_home.py, tests/along-home/config.yaml, tests/conformance/acp_probe.py, tests/support/local_inference.py, tests/test_docs.py, tests/test_harness_routing.py, tests/test_hostconfig.py, tests/test_inference.py, tests/test_inference_cli.py, tests/test_inference_integration.py, tests/test_inference_launch.py, tests/test_pipeline_orchestrator.py, tests/test_runtime_adapters.py, tests/test_webdev_orchestrator_e2e.py, tests/test_webdev_scenarios.py]
---

# Session: Harness config only routing

## Summary
Completed Phase B: normative routing-rule parity across runtime docs, fixed dsh 0.2.2-rc.5 Cordis --patch routing and output parsing, verified all 5 headless harnesses live against local qwen35-9b, passed ALONG_LIVE_INFERENCE=1 integration tests and bounded interactive launch smoke.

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
| 6 | Step 6 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: harness-config-only-routing
- 2026-12-19T23:52:12Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-19T23:54:39Z step 1: pending -> in-progress
- 2026-12-19T23:55:07Z edit scripts/alongkit/inference.py
- 2026-12-19T23:55:08Z edit scripts/alongkit/commands/ops.py
- 2026-12-19T23:55:09Z edit scripts/alongkit/orchestrator.py
- 2026-12-19T23:55:10Z edit scripts/alongkit/commands/inference.py
- 2026-12-19T23:55:11Z edit tests/conformance/acp_probe.py
- 2026-12-19T23:55:12Z edit tests/support/local_inference.py
- 2026-12-19T23:55:27Z edit tests/test_runtime_adapters.py
- 2026-12-19T23:55:28Z edit tests/test_pipeline_orchestrator.py
- 2026-12-19T23:55:29Z edit tests/test_harness_routing.py
- 2026-12-19T23:56:32Z edit tests/test_runtime_adapters.py
- 2026-12-19T23:56:33Z edit tests/test_harness_routing.py
- 2026-12-19T23:56:34Z edit tests/test_pipeline_orchestrator.py
- 2026-12-19T23:57:18Z edit tests/test_runtime_adapters.py
- 2026-12-19T23:57:42Z step 1: in-progress -> passed
- 2026-12-19T23:57:45Z step 2: pending -> in-progress
- 2026-12-19T23:58:02Z edit scripts/alongkit/inference.py
- 2026-12-19T23:58:03Z edit scripts/alongkit/runner/base.py
- 2026-12-19T23:58:04Z edit scripts/alongkit/commands/ops.py
- 2026-12-19T23:58:05Z edit scripts/alongkit/orchestrator.py
- 2026-12-19T23:58:06Z edit scripts/alongkit/runner/opencode.py
- 2026-12-19T23:58:16Z edit tests/test_runtime_adapters.py
- 2026-12-19T23:58:17Z edit tests/test_pipeline_orchestrator.py
- 2026-12-19T23:58:18Z edit tests/test_harness_routing.py
- 2026-12-19T23:59:07Z step 2: in-progress -> passed
- 2026-12-19T23:59:11Z step 3: pending -> in-progress
- 2026-12-19T23:59:28Z edit scripts/alongkit/inference.py
- 2026-12-19T23:59:29Z edit scripts/alongkit/runner/deepseek.py
- 2026-12-19T23:59:30Z edit tests/test_inference.py
- 2026-12-19T23:59:31Z edit tests/test_runtime_adapters.py
- 2026-12-19T23:59:32Z edit tests/test_harness_routing.py
- 2026-12-20T00:00:06Z step 3: in-progress -> passed
- 2026-12-20T00:00:10Z step 4: pending -> in-progress
- 2026-12-20T00:00:18Z edit tests/test_harness_routing.py
- 2026-12-20T00:00:32Z step 4: in-progress -> passed
- 2026-12-20T00:00:37Z step 5: pending -> in-progress
- 2026-12-20T00:00:54Z edit scripts/alongkit/hostconfig.py
- 2026-12-20T00:00:55Z edit config/along-host-config.schema.json
- 2026-12-20T00:00:56Z edit scripts/alongkit/inference.py
- 2026-12-20T00:00:57Z edit scripts/alongkit/commands/inference.py
- 2026-12-20T00:00:58Z edit tests/along-home/config.yaml
- 2026-12-20T00:00:59Z edit tests/test_hostconfig.py
- 2026-12-20T00:01:00Z edit tests/test_inference.py
- 2026-12-20T00:01:01Z edit tests/test_harness_routing.py
- 2026-12-20T00:01:31Z step 5: in-progress -> passed
- 2026-12-20T00:01:35Z step 6: pending -> in-progress
- 2026-12-20T00:01:49Z edit tests/test_harness_routing.py
- 2026-12-20T00:02:57Z edit tests/test_inference_integration.py (x2)
- 2026-12-20T00:02:58Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-20T00:03:20Z step 6: in-progress -> passed
- 2026-12-20T00:06:48Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-20T14:05:11Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T14:06:01Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'harness-config-only-routing' runs the along-team step loop, but no step is in progress, so 'tests/test_w... (x2)
- 2026-12-20T14:06:14Z step 6: passed -> in-progress
- 2026-12-20T14:06:22Z resolved denial d-77eb33 [team_step_active] by retry
- 2026-12-20T14:06:22Z edit tests/test_webdev_scenarios.py
- 2026-12-20T14:06:23Z resolved denial d-d513c0 [team_step_active] by retry
- 2026-12-20T14:06:23Z edit tests/test_webdev_orchestrator_e2e.py
- 2026-12-20T14:07:31Z edit tests/test_webdev_scenarios.py
- 2026-12-20T14:08:37Z step 6: in-progress -> passed
- 2026-12-20T14:12:13Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-20T14:33:57Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-20T14:38:19Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-20T14:41:33Z step 6: passed -> in-progress
- 2026-12-20T14:41:39Z edit tests/test_webdev_scenarios.py
- 2026-12-20T14:41:42Z step 6: in-progress -> passed
- 2026-12-20T14:48:01Z test pass (Pre-Commit Quality Gate)
- 2026-12-20T17:44:29Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T18:07:09Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T18:19:25Z step 6: passed -> in-progress
- 2026-12-20T18:19:54Z edit scripts/alongkit/inference.py
- 2026-12-20T18:19:56Z edit scripts/alongkit/runtime_home.py
- 2026-12-20T18:19:59Z edit scripts/alongkit/runner/deepseek.py
- 2026-12-20T18:20:01Z edit scripts/alongkit/commands/inference.py
- 2026-12-20T18:20:47Z edit tests/test_inference.py
- 2026-12-20T18:21:12Z edit tests/test_harness_routing.py
- 2026-12-20T18:21:13Z edit tests/test_runtime_adapters.py
- 2026-12-20T18:22:03Z edit tests/test_inference_launch.py
- 2026-12-20T18:22:06Z edit docs/topic--local-inference.md
- 2026-12-20T18:22:09Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-20T18:22:11Z edit docs/topic--cli-reference.md
- 2026-12-20T18:22:13Z edit docs/topic--autonomous-environment.md
- 2026-12-20T18:22:15Z edit tests/test_docs.py
- 2026-12-20T18:22:46Z edit tests/test_inference_cli.py
- 2026-12-20T18:24:45Z edit scripts/alongkit/runner/deepseek.py
- 2026-12-20T18:24:46Z edit tests/test_inference_launch.py
- 2026-12-20T18:26:04Z edit .along/ISSUES/feat--harness-config-only-routing.md
- 2026-12-20T18:26:05Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-20T18:26:11Z step 6: in-progress -> passed
- 2026-12-20T18:26:32Z step 6: passed -> in-progress
- 2026-12-20T18:26:37Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-20T18:26:41Z step 6: in-progress -> passed
- 2026-12-20T18:30:18Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 (Step A1 - Shared resolver and mandatory routing)

##### Scope Audited
- `scripts/alongkit/inference.py`: added `ROUTED_RUNTIMES`, `is_routed()`, `prepare_launch()`, exported in `__all__`.
- `scripts/alongkit/commands/ops.py`: replaced opt-in `--inference` block with `is_routed()` + `prepare_launch(..., ensure_endpoint=not dry_run)`; updated `--inference` help text.
- `scripts/alongkit/orchestrator.py`: routed agent stages without `runner_factory` through `_resolve_stage_inference()`, skipped `ensure` and `_ensured_endpoints` caching in `dry_run`, and checked missing default endpoint in `_unsupported_stage_option()`.
- `scripts/alongkit/commands/inference.py`: replaced inline resolve/ensure/launch sequence in `_handle_env()` with `prepare_launch()`; added `dsh` to `--runtime` help text.
- `tests/conformance/acp_probe.py`: delegated `_prepare_probe_inference()` to `prepare_launch()`.
- `tests/support/local_inference.py`: delegated resolve/ensure/launch sequence to `prepare_launch()`.
- `tests/test_harness_routing.py`: added `TestPrepareLaunch`, `TestRunEntryRouting`, `TestPipelineRouting` with hermetic `ALONG_HOME` fixture.
- `tests/test_runtime_adapters.py`: updated `test_cli_run_reachability_for_all_runner_map_keys` to use `hermetic.along_home(self)` (expecting exit 2 for `pi` until Order 20 and interim exit 2 for `dsh` until Step A3).
- `tests/test_pipeline_orchestrator.py`: added hermetic host config to `test_along_run_preflight_checks_binary_and_honors_override`, `test_cli_pipeline_dry_run_and_standalone_directory`, and `test_checkpoint_pause_and_resume_from_stage` (which now require a configured default endpoint for routed runtimes).

##### Verification
- Command: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py tests/test_runtime_adapters.py tests/test_inference_cli.py tests/test_pipeline_orchestrator.py tests/test_acp_probe_logger.py -q`
- Initial run: 108 tests (107 passed after fixing `textio`/`hostconfig` imports, `execution_log` assertion, and pipeline test fixtures; 1 interim failure on `dsh` exit 2 until Step A3, then updated and re-run `tests/test_runtime_adapters.py`).
- All files non-empty and clean ASCII.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted Step A1 suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3, REQ-5, REQ-6]
- Blast Radius: DEGRADED (PASS) [static grep, code-review-graph not invoked]
- Documentation Parity: SKIPPED (Phase B Step B1)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-2

#### Review: Step 2 (Step A2 - Remove login sources from routed children)

##### Scope Audited
- `scripts/alongkit/inference.py`: added `ROUTING_SCRUB_VARS` FrozenSet and exported it in `__all__`.
- `scripts/alongkit/runner/base.py`: when `self.inference is not None`, scrubbed `ROUTING_SCRUB_VARS` (case-insensitive) from both `env_source` and `self.env_overrides`; preserved Order 18's `self._runtime_home_env` application right after the scrub and before `Launch.env` / `secret_env`.
- `scripts/alongkit/runner/codex.py`: verified already using `self._runtime_home_env` (no edits needed).
- `scripts/alongkit/runner/opencode.py`: removed `supports_base_url`, `base_url` constructor param, `self.base_url`, and `build_env()` override; `SUPPORTED_STAGE_OPTIONS = frozenset({"inference"})`.
- `scripts/alongkit/commands/ops.py`: removed `supports_base_url` / `base_url` handling and help text; `--base-url` (both forms) returns exit 2 with removal message naming `inference.endpoints`.
- `scripts/alongkit/orchestrator.py`: removed stage `base_url` forwarding and mutual-exclusion check; `_unsupported_stage_option()` returns removal message naming `inference.endpoints` and `inference: <name>`.
- `tests/test_harness_routing.py`: added `TestLoginScrub` (8 tests covering Claude, Codex, OpenCode, DSH, unrouted unchanged, `_runtime_home_env` survives scrub, `--base-url` flag removed, stage `base_url` removed).
- `tests/test_runtime_adapters.py`: updated `--base-url` assertion and `OpenCodeRunner` `base_url` tests for removal.
- `tests/test_pipeline_orchestrator.py`: updated `test_unsupported_stage_option_fails_with_run_finished` to assert `was removed` and `inference`.

##### Verification
- Command: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py tests/test_runtime_adapters.py tests/test_pipeline_orchestrator.py -q` -> 102 tests OK (skipped=2).
- Grep: `git grep -n "supports_base_url\|--base-url" scripts/` returns only the `--base-url` removal handler in `ops.py` and `supports_base_url: bool = False` in `deepseek.py`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [102/102 targeted Step A2 suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: DEGRADED (PASS) [static grep]
- Documentation Parity: SKIPPED (Phase B Step B1)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-3

#### Review: Step 3 (Step A3 - dsh routing, REQ-2)

##### Scope Audited
- Verified installed `dsh 0.2.2-rc.5` via `dsh --version`, `dsh --help`, `dsh --profile headless --help`, `--dump-default-config`, and `--dump-config-schema`:
  - `dsh --profile headless --help` lists no `--model` CLI flag.
  - `llm-deepseek` defaults `apiKeyEnv: DEEPSEEK_API_KEY`; `llm-pi-ai` accepts custom providers with `api` in `openai-completions`, `openai-responses`, `anthropic-messages`.
  - Setting `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL` does not change `--dump-config` YAML output (noted in `runtime_launch` docstring for Step B2 live smoke verification on Windows).
- `scripts/alongkit/inference.py`: added `dsh`, `deepseek`, and `deepseek-harness` aliases -> `dsh`; added `RUNTIME_API_MAP["dsh"] = "openai-chat"`; documented `dsh 0.2.2-rc.5` findings in `runtime_launch()` docstring; added `elif rt == "dsh":` mapping `DEEPSEEK_BASE_URL=<base_url>/v1`, `DEEPSEEK_MODEL=<model>`, and `DEEPSEEK_API_KEY` via `secret_env`/`secret_refs` (or placeholder in `env` when keyless).
- `scripts/alongkit/runner/deepseek.py`: added `SUPPORTED_STAGE_OPTIONS = frozenset({"inference"})`.
- `tests/test_inference.py`: removed `deepseek` from unsupported list; added `test_runtime_launch_dsh_secret_key`, `test_runtime_launch_dsh_keyless_placeholder`, `test_runtime_launch_dsh_refuses_without_openai_chat`.
- `tests/test_runtime_adapters.py`: removed interim `dsh` exit-2 branch in `test_cli_run_reachability_for_all_runner_map_keys` (now only `pi` exits 2 until Order 20).
- `tests/test_harness_routing.py`: added `deepseek`/`deepseek-harness` to `test_is_routed_aliases`; added `test_run_dsh_dry_run_redacts_key` and `test_run_dsh_refusal_exit_2`.

##### Verification
- Command: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference.py tests/test_harness_routing.py tests/test_runtime_adapters.py -q` -> 87 tests OK (skipped=1).

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [87/87 targeted Step A3 suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2, REQ-6]
- Blast Radius: DEGRADED (PASS) [static grep]
- Documentation Parity: SKIPPED (Phase B Step B1)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-4

#### Review: Step 4 (Step A4 - Dry run never ensures, REQ-6)

##### Scope Audited
- `tests/test_harness_routing.py`: added `TestRunEntryRouting.test_non_adhoc_dry_run_record_redacts_secrets` covering a bound temp repo with issue `fixture-sample-task`, `cloud-b` secret endpoint, `inference.ensure` patched to fail, verifying stdout JSON masks `ANTHROPIC_AUTH_TOKEN` as `<redacted>` and omits `_HR_CLOUD_KEY`, and verifying the on-disk run record written by `handoff.create_run_record()` omits `_HR_CLOUD_KEY` (and notes that `BaseRunner` persists metadata only, without `env`, to disk).
- Production dry-run behavior (`ensure_endpoint=not dry_run` in `ops.py`, `self.dry_run` branch in `orchestrator.py`) was implemented in Step A1. `acp_probe.py` has no dry-run mode and keeps ensuring.

##### Verification
- Command: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_harness_routing.py -q` -> 20 tests OK in 0.217s.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [20/20 tests/test_harness_routing.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-6]
- Blast Radius: DEGRADED (PASS) [test-only addition]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-5

#### Review: Step 5 (Step A5 - Cloud endpoints health_check: false)

##### Scope Audited
- `scripts/alongkit/hostconfig.py`: validated `health_check` is boolean and rejected `health_check: false` combined with `ensure`.
- `config/along-host-config.schema.json`: added `"health_check": { "type": "boolean" }` next to `health_path`.
- `scripts/alongkit/inference.py`: added `health_check: bool = True` to `Endpoint`, read in `_endpoint_from_raw()`, and short-circuited `ensure()` when `not endpoint.health_check`.
- `scripts/alongkit/commands/inference.py`: added `health_check` to `_endpoint_payload()`, skipped probing in `show --health` and printed `skipped (health_check: false)` in text output, and avoided reporting `"healthy": true` in `ensure --json` when `health_check` is false.
- `tests/along-home/config.yaml`: added `health_check: false` to `cloud-test`.
- `tests/test_hostconfig.py`: added `test_health_check_must_be_bool` and `test_health_check_false_with_ensure_is_error`.
- `tests/test_inference.py`: added `test_ensure_skips_probe_when_health_check_false`.
- `tests/test_harness_routing.py`: added `test_cloud_endpoint_launch_built_without_health_request`.

##### Verification
- Command: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hostconfig.py tests/test_inference.py tests/test_inference_cli.py tests/test_harness_routing.py tests/test_along_home_config.py -q` -> 77 tests OK.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [77/77 targeted Step A5 suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [Decision 6 / cloud health]
- Blast Radius: DEGRADED (PASS) [static grep]
- Documentation Parity: SKIPPED (Phase B Step B1)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-6

#### Review: Step 6 (Step A6 - Hermetic fixture and Phase A sweep)

##### Scope Audited
- `tests/test_harness_routing.py`: confirmed shared hermetic fixture uses `hermetic.along_home(self)` and `hermetic.make_repo_fixture(..., test=self)` with zero `shutil.rmtree(..., ignore_errors=True)` calls; added `test_agy_not_routed`.
- `tests/test_inference_integration.py`: updated 4 assertions whose asserted behavior Phase A changed (`deepseek` no longer refused, `--base-url` and stage `base_url` report `was removed`, dry-run stages never call `ensure`, non-dry-run multi-stage calls `ensure` once with `fake_ensure(ep, **_kw)`).
- `tests/test_webdev_scenarios.py`: updated `test_turnkey_webdev_folders_validate_strictly_and_run_hermetically` to seed hermetic `ALONG_HOME/config.yaml` with `inference.default: local-a`, call `hostconfig.clear_cache()`, and assert routed `-m along-local/m-local` on `dry_res["stages"][1]["command"]` (while keeping `cfg["defaults"]["model"]` and `cfg["stages"][1]["model"]` verified `None`).
- `tests/test_webdev_orchestrator_e2e.py`: updated `test_shipped_templates_cli_list_dry_run_and_alias_parity` and `test_webdev_verify_wait_for_user_pause_checkpoint_resume_and_autonomous_fail_fast` to seed hermetic `ALONG_HOME/config.yaml` with `inference.default: local-a`, call `hostconfig.clear_cache()`, and mock `alongkit.inference.health` returning `True` for the non-dry-run phases.
- `.along/ISSUES/feat--harness-config-only-routing/plan.md`: checked Phase A AC1 checkbox ONLY; left all other ACs and Phase B unchecked.
- `.along/ISSUES/feat--harness-config-only-routing.md`: kept `status: in-progress` (NOT closed / NOT moved to `done/`).
- Ran `python scripts/along_exec.py issue sync`, `python scripts/along_kb_sync.py --check`, `python scripts/along_exec.py sanitize` (all exit 0). `along lint scripts/alongkit tests docs .along/ISSUES/feat--harness-config-only-routing` flagged only untouched pre-existing `tests/test_declarative_gates.py:120` (anti-stub test fixture).

##### Verification
- Phase A suite (`tests/test_harness_routing.py`, `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_inference_integration.py`, `tests/test_runtime_adapters.py`, `tests/test_pipeline_orchestrator.py`, `tests/test_hostconfig.py`, `tests/test_acp_probe_logger.py`, `tests/test_along_home_config.py`, `tests/test_zz_hermetic_suite.py`, `tests/test_alongkit.py`): 279/280 on first run + 7/7 on `tests/test_inference_integration.py` after fixing `fake_ensure` signature (skipped=3).
- Targeted follow-up (`tests/test_webdev_scenarios.py`, `tests/test_webdev_orchestrator_e2e.py`, `tests/test_harness_routing.py`, `tests/test_pipeline_orchestrator.py`, `tests/test_zz_hermetic_suite.py`, `tests/test_alongkit.py`): 176/176 passed (skipped=1) in 31.642s.
- `python scripts/along_kb_sync.py --check`: exit 0 (830 relative links verified).
- `python scripts/along_exec.py sanitize`: exit 0 (1710 files scanned, no banned characters).
- Full-suite Pre-Commit Quality Gate runs during `along commit`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [Phase A suite + test_zz_hermetic_suite + test_alongkit]
- Diff Scope Audit: EXECUTED (PASS) [Phase A ONLY; no Order 20, Order 21, or Phase B edits]
- Requirement Traceability: EXECUTED (PASS) [REQ-2, REQ-3, REQ-5, REQ-6, cloud health]
- Blast Radius: DEGRADED (PASS) [static grep]
- Documentation Parity: SKIPPED (Phase B Step B1)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

---

#### Review: Phase B (Step B1 Docs & Parity + Step B2 Live Acceptance & dsh Fix)

##### Scope Audited
- Production `dsh 0.2.2-rc.5` routing fix (verified live against `http://127.0.0.1:8080`, `qwen35-9b`):
  - `scripts/alongkit/inference.py`: added `dsh_patch_yaml()`, `override_dsh_patch_model()`, `patch_path` arg on `interactive_argv()`, `home_files["along-patch.yml"]` in `runtime_launch("dsh", ...)` (disabling `llm-deepseek-account`, configuring `llm-pi-ai` provider `along-local` with `api: openai-completions`, `baseURL: <base_url>/v1`, `apiKeyEnv: DEEPSEEK_API_KEY`, and `agent-default-model`).
  - `scripts/alongkit/runtime_home.py`: added `prepare_dsh_home()`, included `"dsh"` in `needs_home()` and `prepare_for(..., model_override=...)`.
  - `scripts/alongkit/runner/deepseek.py`: emits `--patch <path>` before `--json` and omits `--model` on routed runs; temp patch dir cleaned unconditionally; `parse_output()` routes single-line JSON with `"type"` through NDJSON branch, deduplicates `final.text`, marks `final.reason.kind == "error"` as `fail`, and reads camelCase `inputTokens`/`outputTokens`.
  - `scripts/alongkit/commands/inference.py`: `_handle_env()` writes `along-patch.yml` without Pi extension and emits `--patch <path>`; `_handle_launch()` creates/cleans temp patch dir for `dsh`, applies `--model` override to patch YAML, passes `--patch` after `--profile web`, and never sets an empty env key.
- Step B1 docs & parity:
  - Added identical `<!-- along:routing-rule:start/end -->` block to `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, and `docs/topic--cli-reference.md` (with scope sentence, selection order, free-form endpoint names, and `agy` exception).
  - Updated `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`, and `docs/topic--autonomous-environment.md`: removed stale `--base-url` and old `SUPPORTED_STAGE_OPTIONS` claims, documented `health_check: false` and `dsh` `--patch` contract, rebuilt `docs/INDEX.md` and `llms-full.txt` via `along_kb_sync.py`.
- Tests updated: `tests/test_docs.py` (`test_routing_rule_block_identical`), `tests/test_harness_routing.py`, `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_inference_launch.py`, `tests/test_runtime_adapters.py`.
- Unrelated concurrent-session files left untouched: `.along/ISSUES/feat--shared-checkout-branch-guard.md`, `.along/ISSUES/feat--shared-checkout-branch-guard/`.

##### Verification (Step B2, 2026-12-20, endpoint `local` `http://127.0.0.1:8080`, `qwen35-9b`)
- `inference ensure --json`: exit `0`, `healthy: true`, `profile: qwen35-9b`, `context: 131072`.
- Headless `along run <rt> --adhoc -p "Reply with OK"` (default endpoint, no `--inference`):
  - `claude`: exit `0`, `outcome: "done"`, `model: "local"`, `text: "OK"`, `input_tokens: 26578`, `output_tokens: 2`, `run_id: 36dceebd033543bd818552bbabf80e99`.
  - `codex`: exit `0`, `outcome: "done"`, `model: "local"`, `text: "OK"`, `input_tokens: 8602`, `output_tokens: 2`, `run_id: a10b01189c764d2fb46ac1fc69ec662e`.
  - `opencode`: exit `0`, `outcome: "done"`, `model: "along-local/local"`, `text: "OK"`, `input_tokens: 10932`, `output_tokens: 2`, `run_id: 0660ea5ea6bb45a19f6c6504ddb61cb0`.
  - `pi`: exit `0`, `outcome: "done"`, `model: "local"`, `text: "OK"`, `input_tokens: 6165`, `output_tokens: 2`, `run_id: 9848704b18c049b3b8e31aeab4e8c0c8`.
  - `dsh`: failed before fix (`unknown option '--model'`, then `DeepSeek Messages transport failed`); passed after fix: exit `0`, `outcome: "done"`, `model: "local"`, `text: "OK"`, `input_tokens: 10034`, `output_tokens: 2`, `run_id: 64b28bb230b24c01ba8e35c3e3e6e53a`.
- `ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_inference_integration.py -v`: `7/7` passed (`0` skipped).
- `along inference launch <rt> --dry-run`: exit `0` for all 5 harnesses (`http://127.0.0.1:8080`, scrubbed `ANTIGRAVITY_CONVERSATION_ID`).
- Bounded non-TTY interactive launch smoke (10s cap, piped stdin, `TERM=dumb`): `opencode` alive (10.3s, TUI probe), `dsh` alive (10.4s, `dsh web: http://127.0.0.1:3080/?token=...`), `pi` exited `0` (0.8s, clean EOF), `claude` exited `1` (1.3s, non-TTY `--print` requires prompt), `codex` exited `1` (0.5s, `ERROR: TERM is set to "dumb"` + `%TEMP%` `CODEX_HOME` warning). Temp dir left by `taskkill /F` (`along-dsh-dd8jnwyi`) removed.
- Targeted Phase B tests (`test_docs.py`, `test_harness_routing.py`, `test_inference.py`, `test_inference_cli.py`, `test_inference_launch.py`, `test_runtime_adapters.py`, `test_runtime_home.py`, `test_alongkit.py`, `test_zz_hermetic_suite.py`): `258` ran, `OK (skipped=1)` in `38.292s`.
- `along_kb_sync.py --check`: exit `0` (`833` relative links verified).
- `along sanitize`: exit `0` (`1716` files scanned, no banned characters).
- `along lint`: exit `0`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS)
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted 258/258 + live integration 7/7; full suite via `along wrap`]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1 to REQ-7]
- Blast Radius: DEGRADED (PASS) [static grep]
- Documentation Parity: EXECUTED (PASS) [`test_routing_rule_block_identical` + `along_kb_sync.py --check`]
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS
