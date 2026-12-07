---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-08
slug: orchestrator-webdev-pipeline
agent: antigravity
branch: main
commit: 869d0ee
summary: Add shipped pipeline templates, EXIT_NEEDS_INPUT contract, and checkpoint resume
issues_advanced: []
issues_completed: [feat--orchestrator-webdev-pipeline]
decisions: []
files: [.along/ISSUES/feat--orchestrator-webdev-pipeline.md, docs/topic--multi-runtime-orchestration.md, docs/topic--webdev-verification.md, scripts/along_webdev.py, scripts/alongkit/commands/orchestrator.py, scripts/alongkit/orchestration_profiles.py, scripts/alongkit/orchestrator.py, scripts/alongkit/webdev/checklist.py, scripts/alongkit/webdev/results.py, scripts/alongkit/webdev/runner.py, scripts/alongkit/webdev/steps.py, tests/test_orchestration_profiles.py, tests/test_pipeline_orchestrator.py, tests/test_webdev_engine.py, tests/test_webdev_orchestrator_e2e.py]
---

# Session: Orchestrator webdev pipeline

## Summary
Add shipped pipeline templates, EXIT_NEEDS_INPUT contract, and checkpoint resume

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: orchestrator-webdev-pipeline
- 2026-12-07T23:03:16Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T23:03:42Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T23:23:14Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T23:23:25Z step 1: pending -> in-progress
- 2026-12-07T23:25:51Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-07T23:26:03Z edit scripts/alongkit/orchestrator.py
- 2026-12-07T23:26:04Z edit scripts/alongkit/commands/orchestrator.py
- 2026-12-07T23:26:05Z edit scripts/along_webdev.py
- 2026-12-07T23:26:06Z edit scripts/alongkit/webdev/checklist.py
- 2026-12-07T23:26:16Z edit tests/test_orchestration_profiles.py
- 2026-12-07T23:26:57Z step 1: in-progress -> passed
- 2026-12-07T23:27:02Z step 2: pending -> in-progress
- 2026-12-07T23:29:12Z edit scripts/alongkit/webdev/steps.py
- 2026-12-07T23:29:12Z edit scripts/alongkit/webdev/results.py
- 2026-12-07T23:29:13Z edit scripts/alongkit/webdev/runner.py
- 2026-12-07T23:29:14Z edit scripts/along_webdev.py
- 2026-12-07T23:30:14Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-07T23:30:15Z edit scripts/alongkit/orchestrator.py
- 2026-12-07T23:30:16Z edit scripts/alongkit/commands/orchestrator.py
- 2026-12-07T23:30:29Z edit tests/test_pipeline_orchestrator.py
- 2026-12-07T23:30:30Z edit tests/test_webdev_engine.py
- 2026-12-07T23:31:06Z step 2: in-progress -> passed
- 2026-12-07T23:31:07Z step 3: pending -> in-progress
- 2026-12-07T23:31:47Z edit tests/test_webdev_orchestrator_e2e.py
- 2026-12-07T23:32:16Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-07T23:32:17Z edit docs/topic--webdev-verification.md
- 2026-12-07T23:35:45Z edit .along/ISSUES/feat--orchestrator-webdev-pipeline.md
- 2026-12-07T23:35:46Z step 3: in-progress -> passed

### Review step-1

---
verdict: pass
defects: []
---

#### Step 1 Review: Shipped Named Pipeline Templates & Alias Resolution (REQ-1)

##### Summary of Verification
- Inspected and updated `scripts/alongkit/orchestration_profiles.py` with `PIPELINE_ALIASES` (`webdev-compile-and-verify` -> `webdev-verify`), `BUILTIN_PIPELINES` (`webdev-verify`, `team-loop`), `list_pipeline_names(repo_root)`, and `resolve_pipeline_config()`.
- Verified repo overrides under `.along/orchestration/<name>.yaml` take precedence over built-in templates and aliases, while `${env:VAR:-default}`, `--set KEY=VAL`, and CLI `--runtime`/`--model`/`--effort`/`--timeout` overrides apply uniformly.
- Updated `scripts/alongkit/orchestrator.py` (`PipelineOrchestrator.__init__`) and `scripts/alongkit/commands/orchestrator.py` (`--list` discovery and updated help).
- Added `--issue` support to `along webdev checklist compile` (`scripts/along_webdev.py`, `scripts/alongkit/webdev/checklist.py`) so `webdev-verify`'s `scaffold` stage executes end-to-end.
- Added unit tests in `tests/test_orchestration_profiles.py` and verified targeted suite (`38` ran, `37` passed, `1` skipped opt-in live test), `test_alongkit.py` (`96` passed), `webdev-verify --dry-run`, and `sanitize` (`1480` files scanned, clean).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_orchestration_profiles.py, test_pipeline_orchestrator.py, test_webdev_interactive.py, test_alongkit.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [static search, code-review-graph offline]
- Documentation Parity: SKIPPED (pending Step 3 doc updates)
- Clean Typography: EXECUTED (PASS) [along sanitize]

### Review step-2

---
verdict: pass
defects: []
---

#### Step 2 Review: Structured EXIT_NEEDS_INPUT (Exit Code 3), interactive: true & Checkpoint Resume (REQ-2)

##### Summary of Verification
- Added `EXIT_NEEDS_INPUT = 3` and `WebdevNeedsInputError(RuntimeError)` carrying `reason`, `check_id`, `step_index`, and `user_message` in `scripts/alongkit/webdev/steps.py`.
- Updated `_execute_wait_for_user` to raise `WebdevNeedsInputError` when unattended headless without `simulate_js`, when `ALONG_PROFILE=autonomous` without `simulate_js`, or when `mode='stdin'` lacks a TTY, preserving `RuntimeError` inheritance for backward compatibility.
- Updated `scripts/alongkit/webdev/results.py`, `scripts/alongkit/webdev/runner.py`, and `scripts/along_webdev.py` to record check status `"NEEDS_INPUT"`, emit structured JSON `{"status": "needs-input", "reason": "wait_for_user", "check_id": ..., "step_index": ..., "message": ...}`, and exit with code `3`.
- Added boolean validation and canonical normalization for `interactive` (with `allow_needs_input` alias, defaulting to `False`) in `scripts/alongkit/orchestration_profiles.py`.
- Updated `PipelineOrchestrator` (`scripts/alongkit/orchestrator.py`) and `scripts/alongkit/commands/orchestrator.py` to:
  - Fail fast without `on_fail` retries when `profiles.autonomous_from_env()` or `not interactive` (`"Stage '<id>' requires interactive operator input in unattended run"`).
  - Pause cleanly without `on_fail` retries when `interactive: true` and not autonomous, emit `needs_input` event, write checkpoint JSON (`--checkpoint-file` or `.along/.session/<slug>/runs/<run_id>.checkpoint.json`), and exit `3`.
  - Resume cleanly via `--from-stage <stage_id>` and `--checkpoint-file <path> --resume`, skipping completed preceding stages and preserving `vars_map` and `run_id`.
- Verified `test_webdev_engine.py`, `test_webdev_interactive.py`, `test_pipeline_orchestrator.py`, `test_orchestration_profiles.py`, and `test_alongkit.py` (`159` ran, `158` passed, `1` skipped opt-in live test; zero AST duplicate/relpath/exception violations).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_webdev_engine.py, test_webdev_interactive.py, test_pipeline_orchestrator.py, test_orchestration_profiles.py, test_alongkit.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [static search, code-review-graph offline]
- Documentation Parity: SKIPPED (pending Step 3 doc updates)
- Clean Typography: EXECUTED (PASS)

### Review step-3

---
verdict: pass
defects: []
---

#### Step 3 Review: E2E Hermetic Tests, Docs & Full Verification (REQ-3)

##### Summary of Verification
- Created `tests/test_webdev_orchestrator_e2e.py` verifying:
  - `webdev-verify`, `webdev-compile-and-verify` alias, and `team-loop` discovery (`--list`), `--dry-run`, and runtime/model/effort overrides.
  - Cross-stage `on_fail` rework loop (`verify_browser` exit `1` -> `compile_scenario` feedback injection -> `verify_browser` pass on attempt 2) using real `along webdev checklist compile`, `along webdev validate --strict`, and `along webdev run` subprocesses in `ALONG_WEBDEV_HERMETIC=1`.
  - `wait_for_user` without `simulate_js` exiting `3` (`EXIT_NEEDS_INPUT`), pausing `PipelineOrchestrator` (`status: "needs-input"`, exit `3`, issue-bound `.along/.session/<slug>/runs/<run_id>.checkpoint.json`), resuming via `--checkpoint-file --resume` skipping completed stages and preserving `run_id` / `vars_map`, and failing fast without retry under `ALONG_PROFILE=autonomous` or `interactive: false`.
  - `team-loop` cross-stage rework across `test` and `review` (`VERDICT: FAIL` -> `VERDICT: PASS`).
- Updated `docs/topic--multi-runtime-orchestration.md` and `docs/topic--webdev-verification.md`, and synchronized Knowledge Base via `python scripts/along_kb_sync.py`.
- Ran all Verification Plan gates after the final edits:
  - `tests/test_webdev_orchestrator_e2e.py`, `test_pipeline_orchestrator.py`, `test_orchestration_profiles.py`, `test_webdev_interactive.py`, `test_webdev_engine.py`, `test_alongkit.py`: `163` tests (`1` opt-in live skipped, OK).
  - `along orchestrate pipeline webdev-verify --set input=tests/webdev/dashboard-visual-smoke/checklist.md --set out=testing/smoke.yaml --dry-run`: exit `0`.
  - `python scripts/along_kb_sync.py --check`: exit `0` (`751` root links + `39` subproject links verified).
  - `python scripts/along_exec.py sanitize`: exit `0` (`1481` files scanned, clean).
  - `python .along/scripts/test.py -q`: `2139 passed, 18 skipped, 952 subtests passed` (+ `2` subproject tests `OK`), exit `0`.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py -q: 2139 passed, 18 skipped, 952 subtests passed + 2 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: DEGRADED (PASS) [static search, code-review-graph offline]
- Documentation Parity: EXECUTED (PASS) [docs/topic--multi-runtime-orchestration.md, docs/topic--webdev-verification.md, docs/INDEX.md, llms-full.txt]
- Clean Typography: EXECUTED (PASS) [along sanitize: 1481 files scanned, no banned characters]
