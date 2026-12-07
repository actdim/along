---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-08
slug: webdev-checklist-ps1-workflow
agent: antigravity
branch: main
commit: 5990f9e
summary: Implement WebDev dual-mode HUD, selective service teardown, strict validator, and turnkey scenario folders
issues_advanced: []
issues_completed: [feat--webdev-checklist-ps1-workflow]
decisions: []
files: [.along/ISSUES/feat--webdev-checklist-ps1-workflow.md, docs/topic--cli-reference.md, docs/topic--webdev-verification.md, scripts/along_webdev.py, scripts/alongkit/webdev/checklist.py, scripts/alongkit/webdev/locators.py, scripts/alongkit/webdev/runner.py, scripts/alongkit/webdev/schema.py, scripts/alongkit/webdev/steps.py, skills/along-webdev/SKILL.md, tests/test_webdev_engine.py, tests/test_webdev_interactive.py, tests/test_webdev_scenarios.py, tests/webdev/dashboard-interactive-hud/run.ps1, tests/webdev/dashboard-interactive-hud/scenario.yaml, tests/webdev/dashboard-visual-smoke/checklist.md, tests/webdev/dashboard-visual-smoke/compile.ps1, tests/webdev/dashboard-visual-smoke/pipeline.yaml, tests/webdev/dashboard-visual-smoke/run.ps1, tests/webdev/dashboard-visual-smoke/scenario.yaml]
---

# Session: Webdev checklist ps1 workflow

## Summary
Implement WebDev dual-mode HUD, selective service teardown, strict validator, and turnkey scenario folders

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

### Research

#### Scout Research: webdev-checklist-ps1-workflow

##### Relevant Files & Symbols
- `scripts/alongkit/webdev/runner.py`:
  - `run_scenario(...)`: calls `services.serve_up()` at lines 171-178 without `try...finally:` teardown, and does not accept/pass `simulate`.
  - `handle_run_cli(args)`: passes CLI flags to `run_scenario(...)`.
- `scripts/alongkit/webdev/services.py`:
  - `load_services_state(repo_root)`, `serve_up(repo_root, service_names)`, `serve_down(repo_root, service_names)`, `is_pid_alive(pid)`.
- `scripts/alongkit/webdev/steps.py`:
  - `_execute_wait_for_user(page, step, action, headed)`: currently checks `ALONG_WEBDEV_HERMETIC == "1"` before flag validation, and runs `if simulate_js:` even when `headed=True` without `simulate=True`.
  - `execute_step(...)`, `validate_step(step)`, `resolve_step_action(step)`.
- `scripts/alongkit/webdev/locators.py`:
  - `validate_coordinates_allowed(step_spec)`: checks `"at" in step_spec` unless `allow_coordinates is True`; should also catch nested `"at"` and raw `{x, y}` coordinate targets.
- `scripts/alongkit/webdev/schema.py`:
  - `validate_scenario_dict(data)` and `load_scenario(path_or_content, repo_root, env_dir)`.
- `scripts/alongkit/webdev/checklist.py`:
  - `compile_checklist(repo_root, target, output_path)` and `handle_checklist_cli(args)`.
- `scripts/along_webdev.py`:
  - `_requires_playwright(args)`, `main(argv)`.

##### Existing Patterns & Constraints
- `.gitattributes`: `*.ps1 text eol=crlf`; `*.md`, `*.py`, `*.yaml` use `eol=lf`.
- `tests/test_alongkit.py`: enforces zero duplicate top-level helper names (`TestNoDuplicateHelpers`), zero bare `except:` / `except Exception: pass` (`TestExceptionHandlingGate`), zero raw `os.path.relpath` in `alongkit` (`TestCanonicalPathGate`), and `.gitattributes` EOL compliance (`test_tracked_files_match_gitattributes_newline_policy`).
- `tests/test_zz_hermetic_suite.py`: enforces zero working-tree mutations from unit tests; `testing/` and `.along/artifacts/` and `.along/.session/` are gitignored.
- Universal `stages:` pipeline orchestrator (`scripts/alongkit/orchestrator.py`, `orchestration_profiles.py`, `envcfg.py`) supports `${env:VAR:-default}`, `{var}` substitution, `skills:`, `output_file:`, `extract: yaml`, `validate:`, `on_fail:`, and `--dry-run`.

### Execution Trace

#### Execution Trace: webdev-checklist-ps1-workflow
- 2026-12-07T22:43:17Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T22:44:37Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T22:46:35Z step 1: pending -> in-progress
- 2026-12-07T22:47:25Z edit scripts/alongkit/webdev/locators.py
- 2026-12-07T22:47:26Z edit scripts/alongkit/webdev/steps.py
- 2026-12-07T22:47:27Z edit scripts/alongkit/webdev/runner.py
- 2026-12-07T22:47:28Z edit scripts/alongkit/webdev/schema.py
- 2026-12-07T22:47:29Z edit scripts/alongkit/webdev/checklist.py
- 2026-12-07T22:47:30Z edit scripts/along_webdev.py
- 2026-12-07T22:48:32Z edit scripts/alongkit/webdev/steps.py
- 2026-12-07T22:49:06Z step 1: in-progress -> passed
- 2026-12-07T22:49:07Z step 2: pending -> in-progress
- 2026-12-07T22:49:35Z edit tests/webdev/dashboard-visual-smoke/checklist.md
- 2026-12-07T22:49:36Z edit tests/webdev/dashboard-visual-smoke/pipeline.yaml
- 2026-12-07T22:49:37Z edit tests/webdev/dashboard-visual-smoke/scenario.yaml
- 2026-12-07T22:49:38Z edit tests/webdev/dashboard-interactive-hud/scenario.yaml
- 2026-12-07T22:49:50Z edit tests/webdev/dashboard-visual-smoke/compile.ps1
- 2026-12-07T22:49:51Z edit tests/webdev/dashboard-visual-smoke/run.ps1
- 2026-12-07T22:49:52Z edit tests/webdev/dashboard-interactive-hud/run.ps1
- 2026-12-07T22:50:26Z edit tests/webdev/dashboard-visual-smoke/compile.ps1
- 2026-12-07T22:50:27Z edit tests/webdev/dashboard-visual-smoke/run.ps1
- 2026-12-07T22:50:28Z edit tests/webdev/dashboard-interactive-hud/run.ps1
- 2026-12-07T22:52:39Z edit scripts/alongkit/webdev/runner.py (x2)
- 2026-12-07T22:53:43Z step 2: in-progress -> passed
- 2026-12-07T22:53:43Z step 3: pending -> in-progress
- 2026-12-07T22:54:11Z edit skills/along-webdev/SKILL.md
- 2026-12-07T22:54:12Z edit docs/topic--webdev-verification.md
- 2026-12-07T22:54:13Z edit docs/topic--cli-reference.md
- 2026-12-07T22:54:52Z edit tests/test_webdev_engine.py
- 2026-12-07T22:54:53Z edit tests/test_webdev_interactive.py
- 2026-12-07T22:55:37Z edit tests/test_webdev_scenarios.py (x3)
- 2026-12-07T22:59:36Z edit .along/ISSUES/feat--webdev-checklist-ps1-workflow.md
- 2026-12-07T22:59:37Z step 3: in-progress -> passed
- 2026-12-07T22:59:41Z plan approved (approved issue plan; approved_via: issue-plan)

### Review step-1

#### Step 1 Review: Service Auto-Teardown, Dual-Mode wait_for_user, Validator & Checklist Header

##### Scope Audited
- `scripts/alongkit/webdev/runner.py`: Snapshot pre-running/attached services before `serve_up()`, pass `simulate: bool = False` into `steps.execute_step()`, catch `(RuntimeError, OSError, ValueError, KeyError)` on `serve_up()`, and stop only newly started (`started_by_along == True`, not `attached`, not in `pre_running_names`) services in `finally:`.
- `scripts/alongkit/webdev/steps.py`: Added `simulate: bool = False` to `execute_step` and `_execute_wait_for_user`, enforced pre-hermetic validation (`simulate and not simulate_js` -> `ValueError`; `not headed and not simulate_js and mode != "stdin"` -> `RuntimeError`), and gated automatic simulation on `run_simulated = bool(simulate_js) and (simulate or not headed)`.
- `scripts/alongkit/webdev/locators.py`: Extended `validate_coordinates_allowed` to reject nested `at:` and raw `{x, y}` coordinate targets unless `allow_coordinates: true` is set on the step.
- `scripts/alongkit/webdev/schema.py`: Extended `validate_scenario_dict(data, strict: bool = False)` and `load_scenario(..., strict: bool = False)`, and implemented Playwright-free `handle_validate_cli(args)` (`--strict`, `--json`, exit codes `0|1|2`).
- `scripts/alongkit/webdev/checklist.py`: Added `_render_compiled_scenario_yaml` prepending concise ASCII YAML header comments (`along webdev validate <file> --strict`, `along webdev run <file>`, `--headed`) with LF line endings.
- `scripts/along_webdev.py`: Added `--simulate` to `run` and added `validate <scenario> [--strict] [--json]` subcommand without adding `"validate"` to `_requires_playwright()`.

##### Verification
- `python .along/scripts/test.py tests/test_webdev_engine.py tests/test_webdev_interactive.py tests/test_webdev_scenarios.py tests/test_webdev_services.py tests/test_webdev_bootstrap.py tests/test_webdev_mcp.py tests/test_webdev_protocol.py tests/test_alongkit.py -q`: 167 tests passed, `TestCanonicalPathGate` and `TestExceptionHandlingGate` clean.
- `along graph-impact` (`code-review-graph` mode): HEALTHY, zero unexpected blast radius.
- `python scripts/along_exec.py sanitize`: 1471 files scanned, no banned characters.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [zero empty/truncated files]
- Automated Tests: EXECUTED (PASS) [167 tests across webdev + alongkit suites]
- Diff Scope Audit: EXECUTED (PASS) [scoped to REQ-1, REQ-2, REQ-3]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: EXECUTED (PASS) [code-review-graph healthy]
- Documentation Parity: SKIPPED (deferred to Step 3 per plan)
- Clean Typography: EXECUTED (PASS) [along sanitize clean]

VERDICT: PASS

### Review step-2

#### Step 2 Review: Clean tests/fixtures/webdev/ Split & Turnkey tests/webdev/ Folders

##### Scope Audited
- Deleted 4 misplaced Dashboard files from `tests/fixtures/webdev/`:
  - `run_dashboard_browser_test.py`
  - `demo_dashboard_interactive.py`
  - `dashboard-checklist.md`
  - `webdev-dashboard-test.yaml`
  Remaining in `tests/fixtures/webdev/`: ONLY `good_service.py`, `fatal_service.py`, `crash_service.py`, `noise_service.py`.
- Created `tests/webdev/dashboard-visual-smoke/`:
  - `checklist.md`, `pipeline.yaml` (universal `stages:` pipeline using `${env:ALONG_OPENCODE_MODEL:-DeepSeek-A}`, `along webdev checklist compile` -> `agent` stage with `skills: [along-webdev]`, `extract: yaml`, `validate: "along webdev validate {out_scenario} --strict"`), `scenario.yaml` (targeting `${env:ALONG_WEBDEV_BASE_URL:-http://127.0.0.1:8765}`), `compile.ps1` (`-Runtime`, `-Model`, `-Effort`, `-OutFile`, `-DryRun`, `-Run`), `run.ps1` (`-Headed`, `-Simulate`, `-Check`, `-KeepEvidence`).
- Created `tests/webdev/dashboard-interactive-hud/`:
  - `scenario.yaml` (dual-mode `DEMO-1` with `wait_for_user` + `until_js` + `simulate_js` targeting `${env:ALONG_WEBDEV_BASE_URL:-http://127.0.0.1:8765}`), `run.ps1` (`-Headless`, `-Simulate`, `-KeepEvidence`).
- Refined `scripts/alongkit/webdev/runner.py` pre-running snapshot to avoid skipping teardown when a stale `attached: True` record from an earlier session was replaced by a freshly spawned process.

##### Verification
- `tests/webdev/dashboard-visual-smoke/compile.ps1 -DryRun` (and with `-Runtime -Model -Effort -OutFile -Run`): exited 0, zero dirty files.
- `tests/webdev/dashboard-interactive-hud/run.ps1 -Headless`: `1 PASS, 0 FAIL, 0 NOT RUN`, `dashboard` cleanly stopped after run.
- `tests/webdev/dashboard-visual-smoke/run.ps1`: `2 PASS, 0 FAIL, 0 NOT RUN`, `dashboard` cleanly stopped after run.
- `python .along/scripts/test.py tests/test_webdev_engine.py tests/test_webdev_interactive.py tests/test_webdev_scenarios.py tests/test_webdev_services.py tests/test_alongkit.py -q`: 145 tests passed.
- `along graph-impact scripts/alongkit/webdev/runner.py`: HEALTHY.
- `python scripts/along_exec.py sanitize`: 1477 files scanned, no banned characters.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [all files non-empty, CRLF on .ps1, LF on .yaml/.md]
- Automated Tests: EXECUTED (PASS) [145 unit tests + live CfT smoke and HUD headless runs]
- Diff Scope Audit: EXECUTED (PASS) [scoped to REQ-1, REQ-4]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-4]
- Blast Radius: EXECUTED (PASS) [code-review-graph healthy]
- Documentation Parity: SKIPPED (scheduled for Step 3)
- Clean Typography: EXECUTED (PASS) [along sanitize clean]

VERDICT: PASS

### Review step-3

#### Step 3 Review: Skill, Documentation References & Automated Tests

##### Scope Audited
- `skills/along-webdev/SKILL.md`: Documented `along webdev validate <scenario.yaml> --strict [--json]`, `--simulate` on `along webdev run`, dual-mode `wait_for_user` truth table, selective `finally:` service teardown, `${env:VAR:-default}` interpolation, and turnkey scenario folders under `tests/webdev/`.
- `docs/topic--webdev-verification.md`: Replaced stale `tests/fixtures/webdev/demo_dashboard_interactive.py` reference with `tests/webdev/dashboard-interactive-hud/`, documented `tests/webdev/dashboard-visual-smoke/` checklist/pipeline workflow, `along webdev validate --strict`, `--simulate`, selective service teardown, and `${env:VAR:-default}` interpolation.
- `docs/topic--cli-reference.md`: Added `validate` subcommand and `--simulate` flag on `along webdev run`.
- `llms-full.txt`: Updated via `python scripts/along_kb_sync.py`.
- `tests/test_webdev_engine.py`: Added dual-mode `wait_for_user` truth-table tests across all 4 `headed` x `simulate` combinations, pre-hermetic validation checks, and nested/raw `{x, y}` coordinate rejection tests.
- `tests/test_webdev_interactive.py`: Added tests for `checklist.compile_checklist()` YAML header comments, selective `finally:` teardown of newly started services (including step failure and partial `serve_up()` failure while preserving pre-running and attached services), and `simulate=True` forwarding.
- `tests/test_webdev_scenarios.py`: Added Playwright-free `along webdev validate --strict [--json]` tests (valid, empty `steps`, `not_run`, unknown action, unapproved `{x, y}` vs `allow_coordinates: true`, missing/malformed YAML exit code 2), `tests/fixtures/webdev/` 4-file invariant assertion, and strict validation + hermetic execution + pipeline dry-run tests for `tests/webdev/dashboard-visual-smoke/` and `tests/webdev/dashboard-interactive-hud/`.

##### Verification
- Targeted suites (`test_webdev_engine.py`, `test_webdev_interactive.py`, `test_webdev_scenarios.py`, `test_webdev_services.py`, `test_alongkit.py`, `test_docs.py`, `test_kb_sync.py`): 185 tests passed, `TestNoDuplicateHelpers`, `TestExceptionHandlingGate`, and `TestCanonicalPathGate` clean.
- `python scripts/along_webdev.py validate tests/webdev/dashboard-visual-smoke/scenario.yaml --strict`: exit 0 (`2 check(s)`).
- `python scripts/along_webdev.py validate tests/webdev/dashboard-interactive-hud/scenario.yaml --strict`: exit 0 (`1 check(s)`).
- `powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/compile.ps1 -DryRun`: exit 0, zero dirty files.
- `powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-interactive-hud/run.ps1 -Headless`: exit 0 (`1 PASS, 0 FAIL, 0 NOT RUN`), `dashboard` stopped.
- `python scripts/along_kb_sync.py --check`: exit 0 (`21` root + `5` subproject articles, `750` + `39` links verified).
- `python scripts/along_exec.py sanitize`: exit 0 (`1478` files scanned, no banned characters).
- Full test suite (`python .along/scripts/test.py -q`): `2131 passed, 18 skipped, 952 subtests passed`, plus 2 hermeticity meta-tests passed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [zero empty/truncated files]
- Automated Tests: EXECUTED (PASS) [2131 passed + 185 targeted + live CfT HUD & smoke runs]
- Diff Scope Audit: EXECUTED (PASS) [scoped to REQ-1..REQ-5]
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-5]
- Blast Radius: EXECUTED (PASS) [code-review-graph healthy]
- Documentation Parity: EXECUTED (PASS) [SKILL.md, topic--webdev-verification.md, topic--cli-reference.md, llms-full.txt synced]
- Clean Typography: EXECUTED (PASS) [along sanitize clean]

VERDICT: PASS
