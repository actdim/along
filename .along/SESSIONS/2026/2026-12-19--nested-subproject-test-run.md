---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: nested-subproject-test-run
agent: antigravity
branch: main
commit: 3515b3a6
summary: Delegate workspace member test runs to enclosing root hook or skip without child synthesis; add unified resolve_test_runner and 0-test candidate fallthrough preferring pytest
issues_advanced: []
issues_completed: [bug--nested-subproject-test-run]
decisions: []
files: [.along/ISSUES/bug--nested-subproject-test-run.md, .along/ISSUES/bug--nested-subproject-test-run/plan.md, docs/topic--setup-and-workflow.md, scripts/along_exec.py, scripts/alongkit/gates.py, scripts/alongkit/lifecycle.py, scripts/alongkit/repo.py, tests/test_lifecycle_test_evidence.py, tests/test_subproject_model.py, tests/test_verify_policy.py]
---

# Session: Nested subproject test run

## Summary
Delegate workspace member test runs to enclosing root hook or skip without child synthesis; add unified resolve_test_runner and 0-test candidate fallthrough preferring pytest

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

#### Execution Trace: nested-subproject-test-run
- 2026-12-19T00:33:41Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-19T00:34:16Z step 1: pending -> in-progress
- 2026-12-19T00:34:24Z edit scripts/alongkit/repo.py
- 2026-12-19T00:34:25Z edit tests/test_subproject_model.py
- 2026-12-19T00:34:44Z step 1: in-progress -> passed
- 2026-12-19T00:34:48Z step 2: pending -> in-progress
- 2026-12-19T00:35:48Z edit scripts/alongkit/lifecycle.py
- 2026-12-19T00:35:50Z edit scripts/alongkit/gates.py
- 2026-12-19T00:35:51Z edit tests/test_lifecycle_test_evidence.py
- 2026-12-19T00:36:50Z step 2: in-progress -> passed
- 2026-12-19T00:36:53Z step 3: pending -> in-progress
- 2026-12-19T00:37:20Z edit scripts/alongkit/gates.py
- 2026-12-19T00:37:21Z edit scripts/alongkit/lifecycle.py
- 2026-12-19T00:37:22Z edit scripts/along_exec.py
- 2026-12-19T00:37:23Z edit tests/test_lifecycle_test_evidence.py
- 2026-12-19T00:37:24Z edit tests/test_verify_policy.py
- 2026-12-19T00:37:58Z edit tests/test_lifecycle_test_evidence.py
- 2026-12-19T00:38:48Z step 3: in-progress -> passed
- 2026-12-19T00:38:53Z step 4: pending -> in-progress
- 2026-12-19T00:39:01Z edit docs/topic--setup-and-workflow.md
- 2026-12-19T00:39:29Z step 4: in-progress -> passed
- 2026-12-19T00:39:31Z edit .along/ISSUES/bug--nested-subproject-test-run.md
- 2026-12-19T00:39:46Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-19T00:42:59Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - `repo.workspace_root_of`

VERDICT: PASS

##### Checks
- Implemented `repo.workspace_root_of(path: str) -> Optional[str]` in `scripts/alongkit/repo.py` directly after `monorepo_root_markers` and before `is_intentional_subproject`.
  - Returns `None` if `path` itself holds `.git` (dir or file), matching `enclosing_hook()`.
  - Walks upward from `dirname(os.path.abspath(path))`.
  - Checks `monorepo_root_markers(cur)` before stopping at a `.git` ancestor so the repository root itself may be the workspace root, and stops before climbing above `.git`.
- Added `TestWorkspaceRootOf` in `tests/test_subproject_model.py` using `hermetic.temp_dir(self, "wsroot")` (no `shutil.rmtree(..., ignore_errors=True)`):
  - `test_member_of_pnpm_workspace`
  - `test_member_of_package_json_workspaces`
  - `test_workspace_root_itself_is_none`
  - `test_submodule_boundary_is_none` (also asserts submodule root itself returns `None`)
  - `test_no_marker_is_none`
- Targeted tests: `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_subproject_model.py tests/test_zz_hermetic_suite.py -q` -> Ran 21 tests in 3.426s, OK.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_subproject_model.py, tests/test_zz_hermetic_suite.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [static search, new helper only]
- Documentation Parity: SKIPPED (Step 4 updates docs/topic--setup-and-workflow.md)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - Candidates and resolver

VERDICT: PASS

##### Checks
- Added `TestRunner`, `_is_generated_hook`, `_pyproject_uses_pytest`, `_pytest_configured_or_importable`, `detect_test_candidates`, and `resolve_test_runner` in `scripts/alongkit/lifecycle.py`.
  - `_pyproject_uses_pytest` handles `[tool.pytest.ini_options]`, `project.dependencies`, `project.optional-dependencies`, `dependency-groups`, and `tool.poetry.*` via `tomllib` when available with a Python 3.10 regex fallback (matching `requires-python = ">=3.10"`).
  - `detect_test_candidates` preserves Node (`npm test`), Rust (`cargo test -q`), .NET (solution or test project only), and Python (pytest when configured or importable, then unittest).
  - `resolve_test_runner` follows the exact precedence: hand-written own hook, workspace member delegation (`enclosing-hook` or `workspace-skip`, ignoring auto-generated own hook with notice and never deleting it), non-member auto-generated own hook, detected candidates, none.
- Updated `detect_lifecycle_action(repo_root, "test")` to delegate to `detect_test_candidates` and return `(shlex.join(candidates[0]), True)`. Removed the old `shutil.which("pytest")` branch and left `build` / `dev` branches untouched.
- Updated `gates.detect_test_command(repo_root)` to delegate to `lifecycle.resolve_test_runner(repo_root)` and return `runner.commands[0] if runner.commands else None` (deferred import avoids circular imports).
- Added `TestResolveTestRunner` in `tests/test_lifecycle_test_evidence.py` using `hermetic.temp_dir(self, "resolver")`:
  - `test_pytest_configured_without_pytest_on_path`
  - `test_unittest_only_when_pytest_absent`
  - `test_hand_written_hook_wins_in_member`
  - `test_generated_hook_in_member_uses_enclosing_hook`
  - `test_member_without_enclosing_hook_is_skipped`
- Targeted tests: `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_lifecycle_test_evidence.py tests/test_verify_policy.py tests/test_wrap_atomicity.py tests/test_lint_unstaged.py tests/test_commit.py tests/test_zz_hermetic_suite.py -q` -> Ran 92 tests in 38.667s, OK.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [6 test modules, 92 tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: DEGRADED (PASS) [static search across scripts/ and tests/]
- Documentation Parity: SKIPPED (Step 4 updates docs/topic--setup-and-workflow.md)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - Gate and `along test` use the resolver; 0-test fallthrough

VERDICT: PASS

##### Checks
- Updated `gates.run_test_gate` (`scripts/alongkit/gates.py`):
  - Resolves runner via `lifecycle.resolve_test_runner(repo_root)`, prints `runner.note` when non-empty, returns `TESTS_SKIPPED` for `workspace-skip`.
  - Runs candidates with `cwd=runner.root`; for `source == "detected"`, loops over `runner.commands` and falls through on `res.ok and executed == 0` with `-> [<label>] <cmd>: 0 tests discovered; trying <next>`.
  - Keeps `ALONG_ATTRIBUTED_FILES` relative to `repo_root` (Order 12 scope untouched).
  - Records run/trace once after the loop for `repo_root`.
- Updated `lifecycle.run_lifecycle_command` and `_run_lifecycle_command` (`scripts/alongkit/lifecycle.py`):
  - Added `fallback_cmds: Sequence[Sequence[str]] = ()` keyword.
  - Both passthrough and distill branches fall through to `fallback_cmds` when `code == 0` and `tests_ran(...) == 0`; existing no-tests handling runs only for the final candidate.
- Updated `scripts/along_exec.py` (`cmd == "test"` branch only; `build`/`dev` untouched):
  - Uses `lifecycle.resolve_test_runner(repo_root)`, prints `runner.note` if set.
  - `hook` / `enclosing-hook`: runs hook in `runner.root` without synthesis.
  - `workspace-skip`: exits 0 without writing anything.
  - `detected`: preserves non-installed run-without-synthesis path and installed synthesis path, passing `fallback_cmds` (with `extra_args`) into `run_lifecycle_command`.
  - `none`: preserves non-installed exit 2 and installed unconfigured template synthesis.
- Added tests:
  - `tests/test_lifecycle_test_evidence.py`: `test_member_test_run_writes_nothing_in_child` (using `hermetic.temp_dir(self, "member-run")` and `hermetic.isolated_home_env()`, nested `.along/ISSUES/` member in pnpm workspace). Fixed missing `.along/ISSUES/` in initial fixture so `find_repo_root()` resolves to the member context; re-ran and passed.
  - `tests/test_verify_policy.py`: `test_zero_test_candidate_falls_through_to_next`, `test_all_candidates_zero_keeps_none_executed`, `test_workspace_skip_returns_skipped`.
- Targeted tests:
  - Task 77 (`test_subproject_model`, `test_lifecycle_test_evidence`, `test_verify_policy`, `test_lifecycle_hooks`, `test_wrap_atomicity`, `test_zz_hermetic_suite`): 87/88 passed (all tests in `test_subproject_model`, `test_verify_policy`, `test_lifecycle_hooks`, `test_wrap_atomicity`, `test_zz_hermetic_suite` passed; only initial `test_member_test_run_writes_nothing_in_child` fixture lacked `.along/ISSUES/`).
  - Task 83 (`test_lifecycle_test_evidence`, `test_lint_unstaged`, `test_commit`, `test_zz_hermetic_suite`): Ran 60 tests in 32.744s, OK.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted suites green, including test_zz_hermetic_suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: DEGRADED (PASS) [static search across scripts/ and tests/]
- Documentation Parity: SKIPPED (Step 4 updates docs/topic--setup-and-workflow.md)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - Docs

VERDICT: PASS

##### Checks
- Updated `docs/topic--setup-and-workflow.md` under `Zero-Config Auto-Synthesis & Status Tags` to document:
  - Unified `lifecycle.resolve_test_runner()` workspace delegation (hand-written hook precedence, `repo.workspace_root_of()` stopping at `.git`, delegating to enclosing hook or skipping without child synthesis, ignoring auto-generated member hooks without deleting them, intentional subprojects not exempt).
  - Python pytest preference (`sys.executable -m pytest -q` before unittest when configured in `pyproject.toml`, `pytest.ini`, `conftest.py`, or importable via `importlib.util.find_spec("pytest")`, without requiring `pytest` on `PATH`).
  - 0-test fallthrough for `detected` candidates only.
- Executed `python scripts/along_kb_sync.py` (exit 0; recompiled `llms-full.txt`, 817 relative links verified, routing gate clean).
- Executed `python scripts/along_kb_sync.py --check` (exit 0).
- Executed `python scripts/along_exec.py lint` on all 8 modified source/test/doc files (all checks passed).
- Executed `python scripts/along_exec.py sanitize` (1676 files scanned, no banned characters).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (full suite deferred to Wrap Quality Gate per plan execution instructions)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: EXECUTED (PASS) [KB sync + lint verified]
- Documentation Parity: EXECUTED (PASS) [docs/topic--setup-and-workflow.md]
- Clean Typography: EXECUTED (PASS) [1676 files scanned, no banned characters]
