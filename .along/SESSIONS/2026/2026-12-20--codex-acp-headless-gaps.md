---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-20
slug: codex-acp-headless-gaps
agent: antigravity
branch: feat/release-5-0-planning
commit: 34599b8d
summary: Added alongkit.runtime_home (isolated CODEX_HOME with config.toml and hooks.json, codex_sandbox_mode, CODEX_ACP_HOOKS_TRUSTED=False), BaseRunner._runtime_home_env, CodexRunner isolated home and --dangerously-bypass-hook-trust probe/refusal, acp_probe reuse with non-Auto-review mode and hook_gap reporting, hermetic tests, and docs.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [bug--codex-acp-headless-gaps]
decisions: []
files: [.along/ISSUES/bug--codex-acp-headless-gaps.md, .along/ISSUES/bug--codex-acp-headless-gaps/plan.md, docs/topic--local-inference.md, docs/topic--multi-runtime-orchestration.md, scripts/alongkit/runner/base.py, scripts/alongkit/runner/codex.py, scripts/alongkit/runtime_home.py, tests/conformance/acp_probe.py, tests/test_acp_probe_logger.py, tests/test_runtime_adapters.py, tests/test_runtime_home.py]
---

# Session: Codex acp headless gaps

## Summary
Added alongkit.runtime_home (isolated CODEX_HOME with config.toml and hooks.json, codex_sandbox_mode, CODEX_ACP_HOOKS_TRUSTED=False), BaseRunner._runtime_home_env, CodexRunner isolated home and --dangerously-bypass-hook-trust probe/refusal, acp_probe reuse with non-Auto-review mode and hook_gap reporting, hermetic tests, and docs.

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

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: codex-acp-headless-gaps
- 2026-12-19T23:22:37Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-19T23:23:56Z step 1: pending -> in-progress
- 2026-12-19T23:24:10Z edit scripts/alongkit/runtime_home.py
- 2026-12-19T23:24:11Z edit tests/test_runtime_home.py
- 2026-12-19T23:24:22Z step 1: in-progress -> passed
- 2026-12-19T23:24:25Z step 2: pending -> in-progress
- 2026-12-19T23:24:55Z edit scripts/alongkit/runner/base.py
- 2026-12-19T23:24:56Z edit scripts/alongkit/runner/codex.py
- 2026-12-19T23:25:34Z edit tests/test_runtime_adapters.py (x2)
- 2026-12-19T23:25:58Z step 2: in-progress -> passed
- 2026-12-19T23:26:02Z step 3: pending -> in-progress
- 2026-12-19T23:26:21Z edit tests/conformance/acp_probe.py
- 2026-12-19T23:26:22Z edit tests/test_acp_probe_logger.py
- 2026-12-19T23:26:36Z step 3: in-progress -> passed
- 2026-12-19T23:26:40Z step 4: pending -> in-progress
- 2026-12-19T23:26:51Z edit docs/topic--local-inference.md
- 2026-12-19T23:26:52Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-19T23:27:54Z step 4: in-progress -> passed
- 2026-12-19T23:28:11Z edit .along/ISSUES/bug--codex-acp-headless-gaps.md
- 2026-12-19T23:28:26Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md
- 2026-12-19T23:31:46Z test FAIL (Wrap Quality Gate)
- 2026-12-19T23:49:45Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: `runtime_home` library

##### Verdict
VERDICT: PASS

##### Findings
- Added `scripts/alongkit/runtime_home.py` with library-module guard, `CODEX_ACP_HOOKS_TRUSTED: Final[bool] = False`, `temp_runtime_home(prefix)`, `codex_config_toml(endpoint, launch)`, `prepare_codex_home(home, endpoint, launch, *, repo_root)`, and `codex_sandbox_mode(environ, *, transport="oneshot")`.
- `codex_config_toml()` reads key env name strictly from `launch.secret_refs.values()`, then `launch.env`, then `inference.DEFAULT_CODEX_KEY_ENV`; no `api_key_env` references and no secret literals written.
- `prepare_codex_home()` calls `hooks_config.install_codex_hooks(repo_root=repo_root, is_global=True, target_home=home)` and raises `RuntimeError` when status is `"failed"`.
- Added `tests/test_runtime_home.py` using `hermetic.along_home(self)` and `hermetic.temp_dir(self, ...)` (no `shutil.rmtree(..., ignore_errors=True)`). Unique helper name `_rh_seed_fake_hook`.
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_runtime_home.py -q`: 5 tests passed in 0.058s.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [2 new non-empty files]
- Automated Tests: EXECUTED (PASS) [tests/test_runtime_home.py: 5 passed]
- Diff Scope Audit: EXECUTED (PASS) [scoped to Step 1]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3 groundwork]
- Blast Radius: EXECUTED (PASS) [new standalone module, zero existing callers affected]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-2

#### Step 2 Review: One-shot `CodexRunner` on an isolated home

##### Verdict
VERDICT: PASS

##### Findings
- Added `self._runtime_home_env: Dict[str, str] = {}` to `BaseRunner.__init__` and applied it in `BaseRunner.build_env()` after `self.env_overrides` and before `Launch.env` / `Launch.secret_env` (per Decision 5 override, not `env_overrides`).
- Updated `scripts/alongkit/runner/codex.py`:
  - Added module-level `_HOOK_TRUST_BYPASS_CACHE` and `_supports_hook_trust_bypass(binary, cli_version)` probing `[binary, "exec", "--help"]` with `timeout=10` and caching by `(binary, cli_version)`.
  - `CodexRunner.role_args()` uses `runtime_home.codex_sandbox_mode(os.environ, transport="oneshot")`.
  - `CodexRunner.build_command()` inserts `--dangerously-bypass-hook-trust` immediately after `"exec"` when `self.inference is not None`.
  - `CodexRunner.execute_run()` leaves non-inference runs unchanged; on `dry_run=True` sets `self._runtime_home_env = {"CODEX_HOME": "<temp, created at run>"}` without touching disk and clears it in `finally:`; on live runs probes `--dangerously-bypass-hook-trust` (failing closed with `RuntimeError`), resolves the endpoint via `inference.resolve()`, prepares an isolated `temp_runtime_home("along-codex-")` with `config.toml` + `hooks.json`, sets `self._runtime_home_env = {"CODEX_HOME": home}`, and clears it in `finally:`.
- Added 5 hermetic unit tests to `tests/test_runtime_adapters.py`: `test_codex_container_sandbox_and_trust_flag`, `test_codex_isolated_home_lifecycle`, `test_codex_refuses_without_trust_bypass_flag`, `test_codex_dry_run_creates_no_home`, `test_codex_without_inference_unchanged`.
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_runtime_adapters.py tests/test_inference.py tests/test_inference_integration.py -q` (fixed one test assertion where `mock_help` also observed `proc.git` calls since `codex.proc` and `base.proc` share the module object, and tracked both temp homes). Re-ran `tests/test_runtime_adapters.py`: 53 passed, 1 skipped in 12.177s.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_runtime_adapters.py: 53 passed, 1 skipped; test_inference.py + test_inference_integration.py: passed in previous run]
- Diff Scope Audit: EXECUTED (PASS) [scoped to Step 2 and Decision 5]
- Requirement Traceability: EXECUTED (PASS) [REQ-2, REQ-3]
- Blast Radius: EXECUTED (PASS) [BaseRunner._runtime_home_env additive, defaults to {}; non-inference CodexRunner unchanged]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-3

#### Step 3 Review: ACP probe uses `runtime_home` and never selects Auto review

##### Verdict
VERDICT: PASS

##### Findings
- Updated `tests/conformance/acp_probe.py`:
  - Removed `_codex_acp_config_toml()` and unused `along_envcfg` import; imported `contextlib`, `Mapping`, and `alongkit.runtime_home as along_runtime_home`.
  - Replaced inline `mkdtemp("along-acp-codex-")` + `shutil.rmtree(codex_home_dir, ignore_errors=True)` with `contextlib.ExitStack` entering `along_runtime_home.temp_runtime_home("along-acp-codex-")` and calling `along_runtime_home.prepare_codex_home(...)`. Registered `probe_along_home` cleanup callbacks on the same stack so `--along-home` temp dirs also clean up if `prepare_codex_home()` fails.
  - Preserved Order 16 (`--along-home`, `seed_home`, `global_dir`) support unchanged.
  - Added pure helpers `_codex_probe_mode(runtime, inference, explicit_mode, environ)` and `_hook_gap(runtime, tool_calls, hook_events)`.
  - `run_probe()` applies `_codex_probe_mode(...)` for `session/set_mode` (recording `summary["mode_set"]`) and sets `summary["hook_gap"]` when Codex executes tool calls with no hook events.
- Added `test_codex_probe_mode_defaults_to_workspace_write` and `test_hook_gap_reported_when_tools_without_hooks` in `tests/test_acp_probe_logger.py`.
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_acp_probe_logger.py -q`: 10 passed in 0.160s.
- Confirmed `git grep -n "api_key_env" -- tests/conformance/acp_probe.py scripts/alongkit/runtime_home.py` returns no matches.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_acp_probe_logger.py: 10 passed]
- Diff Scope Audit: EXECUTED (PASS) [scoped to Step 3; Order 16 preserved]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: EXECUTED (PASS) [only tests/conformance/acp_probe.py and its logger test]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-4

#### Step 4 Review: Docs and Order 23 contract

##### Verdict
VERDICT: PASS

##### Findings
- Updated `docs/topic--local-inference.md`:
  - Added `scripts/alongkit/runtime_home.py` and `scripts/alongkit/runner/codex.py` to `sources:` and bumped `updated: 2026-12-20`.
  - Updated the ACP probe bullet to reflect isolated `CODEX_HOME` (`config.toml` + `hooks.json`), non-Auto-review mode, and `hook_gap`.
  - Added section `5.1 Codex Headless Isolation, Hook Trust & Container Sandbox` covering isolated `CODEX_HOME` via `BaseRunner._runtime_home_env`, `--dangerously-bypass-hook-trust` probe/refusal, no `agent` mode, `ALONG_CONTAINER=1` full-access sandbox rationale (bwrap userns), and `CODEX_ACP_HOOKS_TRUSTED = False`.
- Updated `docs/topic--multi-runtime-orchestration.md`:
  - Added `scripts/alongkit/runtime_home.py` to `sources:` and bumped `updated: 2026-12-20`.
  - Documented `BaseRunner._runtime_home_env` and the Order 23 contract (`CODEX_ACP_HOOKS_TRUSTED = False`, `codex_sandbox_mode()`).
- Ran `python scripts/along_kb_sync.py` and `python scripts/along_kb_sync.py --check` (829 relative links verified, clean).
- Ran `python scripts/along_exec.py lint` (clean) and `python scripts/along_exec.py sanitize` (1708 files scanned, no banned characters).
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_runtime_home.py tests/test_runtime_adapters.py tests/test_acp_probe_logger.py tests/test_inference.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q`: 180 tests passed, 1 skipped in 29.082s.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [180 passed, 1 skipped]
- Diff Scope Audit: EXECUTED (PASS) [scoped to Step 4]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3 + Order 23 contract]
- Blast Radius: EXECUTED (PASS) [docs + KB sync verified]
- Documentation Parity: EXECUTED (PASS) [topic--local-inference.md, topic--multi-runtime-orchestration.md]
- Clean Typography: EXECUTED (PASS) [sanitize: 1708 files clean]
