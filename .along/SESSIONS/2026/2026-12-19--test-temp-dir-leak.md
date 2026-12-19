---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: test-temp-dir-leak
agent: antigravity
branch: main
commit: 7d135d8e
summary: 'Eliminated test temp dir leaks via run-root temp redirection, RunReport leak check, sweep_stale_runs, legacy_temp_candidates, and --clean-temp [--yes] in alongkit.testenv and .along/scripts/test.py; added hermetic.TEST_PREFIX, temp_dir, along_home, HermeticTestCase, and make_repo_fixture(..., test=self) with Windows-safe rmtree across tests/hermetic.py; migrated all 10 measured leaking test files plus 4 additional along-test-* make_repo_fixture callers caught by the new REQ-4 leak check (test_daemon_subprocess_pool.py, test_runtime_adapters.py, test_issue_stub_validation.py, test_lifecycle_wrap.py) without editing assertions; added AST ratchet test_04_temp_cleanup_uses_hermetic_helper (102-file legacy allowlist) and included it in xdist meta_suite; updated docs/topic--setup-and-workflow.md and synced llms-full.txt. Operator-only checks (not executed by agent): two consecutive full runs with before/after %TEMP% count, and python .along/scripts/test.py --clean-temp [--yes].'
issues_advanced: []
issues_completed: [debt--test-temp-dir-leak]
decisions: []
files: [.along/ISSUES/debt--test-temp-dir-leak.md, .along/ISSUES/debt--test-temp-dir-leak/plan.md, .along/scripts/test.py, docs/topic--setup-and-workflow.md, scripts/alongkit/testenv.py, tests/hermetic.py, tests/test_daemon_subprocess_pool.py, tests/test_destructive_command.py, tests/test_entity_reference_integrity.py, tests/test_git_gate_enforcement.py, tests/test_issue_stub_validation.py, tests/test_lifecycle_wrap.py, tests/test_lint_unstaged.py, tests/test_parallel_closeout.py, tests/test_runtime_adapters.py, tests/test_session_records.py, tests/test_shell_classification.py, tests/test_test_runner.py, tests/test_testenv.py, tests/test_worktree.py, tests/test_wrap_engine_writes.py, tests/test_zz_hermetic_suite.py]
---

# Session: Test temp dir leak

## Summary
Eliminated test temp dir leaks via run-root temp redirection, RunReport leak check, sweep_stale_runs, legacy_temp_candidates, and --clean-temp [--yes] in alongkit.testenv and .along/scripts/test.py; added hermetic.TEST_PREFIX, temp_dir, along_home, HermeticTestCase, and make_repo_fixture(..., test=self) with Windows-safe rmtree across tests/hermetic.py; migrated all 10 measured leaking test files plus 4 additional along-test-* make_repo_fixture callers caught by the new REQ-4 leak check (test_daemon_subprocess_pool.py, test_runtime_adapters.py, test_issue_stub_validation.py, test_lifecycle_wrap.py) without editing assertions; added AST ratchet test_04_temp_cleanup_uses_hermetic_helper (102-file legacy allowlist) and included it in xdist meta_suite; updated docs/topic--setup-and-workflow.md and synced llms-full.txt. Operator-only checks (not executed by agent): two consecutive full runs with before/after %TEMP% count, and python .along/scripts/test.py --clean-temp [--yes].

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 1 | yes |
| 5 | Step 5 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: test-temp-dir-leak
- 2026-12-19T00:14:05Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-19T00:14:54Z step 1: pending -> in-progress
- 2026-12-19T00:15:17Z edit scripts/alongkit/testenv.py (x2)
- 2026-12-19T00:15:32Z edit tests/test_testenv.py (x3)
- 2026-12-19T00:15:52Z step 1: in-progress -> passed
- 2026-12-19T00:16:01Z step 2: pending -> in-progress
- 2026-12-19T00:16:17Z edit tests/hermetic.py (x5)
- 2026-12-19T00:16:43Z edit tests/test_testenv.py (x5)
- 2026-12-19T00:16:56Z step 2: in-progress -> passed
- 2026-12-19T00:17:02Z step 3: pending -> in-progress
- 2026-12-19T00:17:29Z edit .along/scripts/test.py (x2)
- 2026-12-19T00:17:40Z edit tests/test_test_runner.py (x2)
- 2026-12-19T00:18:12Z step 3: in-progress -> passed
- 2026-12-19T00:18:17Z step 4: pending -> in-progress
- 2026-12-19T00:18:43Z edit tests/test_destructive_command.py
- 2026-12-19T00:18:44Z edit tests/test_entity_reference_integrity.py
- 2026-12-19T00:18:45Z edit tests/test_git_gate_enforcement.py
- 2026-12-19T00:18:46Z edit tests/test_lint_unstaged.py
- 2026-12-19T00:18:47Z edit tests/test_shell_classification.py
- 2026-12-19T00:19:11Z edit tests/test_parallel_closeout.py
- 2026-12-19T00:19:12Z edit tests/test_session_records.py
- 2026-12-19T00:19:13Z edit tests/test_test_runner.py
- 2026-12-19T00:19:14Z edit tests/test_worktree.py
- 2026-12-19T00:19:15Z edit tests/test_wrap_engine_writes.py
- 2026-12-19T00:21:41Z step 4: in-progress -> passed
- 2026-12-19T00:21:46Z step 5: pending -> in-progress
- 2026-12-19T00:22:00Z edit tests/test_zz_hermetic_suite.py
- 2026-12-19T00:22:01Z edit docs/topic--setup-and-workflow.md
- 2026-12-19T00:22:22Z edit tests/test_zz_hermetic_suite.py
- 2026-12-19T00:22:30Z edit .along/scripts/test.py
- 2026-12-19T00:22:44Z step 5: in-progress -> passed
- 2026-12-19T00:23:20Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-19T00:23:34Z edit .along/ISSUES/debt--test-temp-dir-leak.md
- 2026-12-19T00:23:48Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-19T00:27:01Z test FAIL (Wrap Quality Gate)
- 2026-12-19T00:27:35Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'test-temp-dir-leak' runs the along-team step loop, but no step is in progress, so 'tests/test_daemon_sub...
- 2026-12-19T00:27:36Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'test-temp-dir-leak' runs the along-team step loop, but no step is in progress, so 'tests/test_runtime_ad...
- 2026-12-19T00:27:36Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'test-temp-dir-leak' runs the along-team step loop, but no step is in progress, so 'tests/test_issue_stub...
- 2026-12-19T00:27:37Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'test-temp-dir-leak' runs the along-team step loop, but no step is in progress, so 'tests/test_lifecycle_...
- 2026-12-19T00:27:37Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'test-temp-dir-leak' runs the along-team step loop, but no step is in progress, so 'tests/test_zz_hermeti...
- 2026-12-19T00:27:43Z step 4: passed -> in-progress
- 2026-12-19T00:27:43Z step 4: retry 1/2
- 2026-12-19T00:27:49Z resolved denial d-f50e88 [team_step_active] by retry
- 2026-12-19T00:27:49Z edit tests/test_daemon_subprocess_pool.py
- 2026-12-19T00:27:50Z resolved denial d-78ba6b [team_step_active] by retry
- 2026-12-19T00:27:50Z edit tests/test_runtime_adapters.py
- 2026-12-19T00:27:51Z resolved denial d-4b8227 [team_step_active] by retry
- 2026-12-19T00:27:51Z edit tests/test_issue_stub_validation.py
- 2026-12-19T00:27:52Z resolved denial d-a37831 [team_step_active] by retry
- 2026-12-19T00:27:52Z edit tests/test_lifecycle_wrap.py
- 2026-12-19T00:27:53Z resolved denial d-e8c1c1 [team_step_active] by retry
- 2026-12-19T00:27:53Z edit tests/test_zz_hermetic_suite.py

##### Fix Loop - Step 4 (Attempt 1/2)
- type: fix_loop
- step: 4
- attempt: 1
- trigger: Wrap Quality Gate full run passed all 2490 tests and 3 meta_suite tests, then REQ-4 leak check exited 1 on 18 `along-test-*` leftovers from 4 unmigrated `make_repo_fixture()` callers using `shutil.rmtree(..., ignore_errors=True)`.
- action: Passed `test=self` to `make_repo_fixture` and removed `shutil.rmtree(..., ignore_errors=True)` in `tests/test_daemon_subprocess_pool.py`, `tests/test_runtime_adapters.py`, `tests/test_issue_stub_validation.py`, and `tests/test_lifecycle_wrap.py`; removed `tests/test_issue_stub_validation.py` from `LEGACY_RMTREE_IGNORE_ERRORS` in `tests/test_zz_hermetic_suite.py` (103 -> 102). Zero assertions changed.
- outcome: PASS (122 passed, 1 skipped, 3 subtests passed, zero Leak check errors).
- 2026-12-19T00:29:04Z step 4: in-progress -> passed
- 2026-12-19T00:32:22Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - Temp redirection, finish report, sweep (alongkit.testenv)

##### Checks
- Signatures match plan:
  - `RunReport(leftovers: List[str], removed: bool)` frozen dataclass, leftovers sorted with `along-test-*` first.
  - `TestRun.saved_temp: Dict[str, Optional[str]] = field(default_factory=dict)`.
  - `finish_run(run: TestRun) -> RunReport` collects `<root>/tmp` leftovers, removes `run.root`, restores saved `TMP`/`TEMP`/`TMPDIR`, `tempfile.tempdir`, and `_ORIG_TEMP_ROOT` only when `run.owner` is True.
  - `sweep_stale_runs(max_age_hours: float = 24, temp_root: Optional[str] = None) -> int` skips symlinks, bare `along`, and active `ALONG_TEST_RUN_ROOT`. Defaults to `_ORIG_TEMP_ROOT` saved before redirection.
  - `legacy_temp_candidates(prefixes: Sequence[str], max_age_hours: float = 24, temp_root: Optional[str] = None) -> List[str]` skips symlinks, non-directories, and bare `along`.
- `start_run` creates `<root>/tmp`, redirects `TMP`/`TEMP`/`TMPDIR` and `tempfile.tempdir`, saves pre-run values, records `_ORIG_TEMP_ROOT` before redirection, and runs `sweep_stale_runs(temp_root=orig_temp)` when `owner` is True.
- Targeted tests: `tests/test_testenv.py` (11 tests) passed in 0.195s including all 5 new `TestTempRedirection` tests.
- Typography: pure ASCII.
- Scope: only `scripts/alongkit/testenv.py` and `tests/test_testenv.py`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_testenv.py: 11 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [git grep: callers are .along/scripts/test.py, tests/conftest.py, tests/test_testenv.py]
- Documentation Parity: SKIPPED (Step 5 covers docs)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-2

#### Review: Step 2 - Per-test API in tests/hermetic.py

##### Checks
- `tests/hermetic.py` now defines:
  - `TEST_PREFIX = "along-test-"`
  - `rmtree = testenv.rmtree_robust`
  - `temp_dir(test: unittest.TestCase, name: str = "") -> str` (uses `_mkdtemp_outside_repo`, immediately calls `test.addCleanup(rmtree, path)`)
  - `along_home(test: unittest.TestCase, seed_from: Optional[str] = None) -> str` (creates under `temp_dir(test, "home")`, optional `testenv.seed_home`, patches `ALONG_HOME` via `mock.patch.dict`, clears `alongkit.hostconfig` cache on enter and exit in proper LIFO order after env restore)
  - `HermeticTestCase` with `tmp(name="")` and `home(seed_from=None)`
- `make_repo_fixture` defaults to `prefix="along-test-fixture-"` with keyword-only `test: Optional[unittest.TestCase] = None` registering `addCleanup(rmtree, raw_root)` immediately after creation.
- `repo_fixture` defaults to `prefix="along-test-fixture-"` and uses `rmtree`.
- `_mkdtemp_outside_repo`, `isolated_home`, and `installer_checkout` use `rmtree` (zero `shutil.rmtree(..., ignore_errors=True)` left in `tests/hermetic.py`).
- Targeted tests: `tests/test_testenv.py` (15 tests) passed in 0.215s, including all 4 new `TestHermeticHelpers` tests.
  - Note: in `test_make_repo_fixture_registers_cleanup_with_test`, checked `os.path.basename(os.path.realpath(path))` because Windows `to_short_path` shortens long basenames to 8.3 format when `simulate_short_path=True`.
- Typography: pure ASCII.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_testenv.py: 15 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: DEGRADED (PASS) [git grep: along-fixture- only existed in tests/hermetic.py]
- Documentation Parity: SKIPPED (Step 5 covers docs)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-3

#### Review: Step 3 - Runner integration (leak check, basetemp, clean-temp flag)

##### Checks
- `.along/scripts/test.py`:
  - Uses `RunReport` returned by `testenv.finish_run(run)` in both runner paths via `try / except SystemExit / finally`.
  - Exact output on `along-test-*` leftovers:
    `[Error] Leak check: <n> temp director(y|ies) created through tests/hermetic.py were not removed:` followed by `  - <basename>` lines; converts exit code 0 to 1 while preserving non-zero test exit codes.
  - Exact output on legacy leftovers:
    `[Notice] <n> legacy temp director(y|ies) left by tests not yet using hermetic.temp_dir (removed with the run root): <prefixes>`.
  - Verified `--basetemp` already lives under `<root>/pytest/basetemp` (no `along-pytest-` `mkdtemp`).
  - Parses `--clean-temp` and `--yes` before the syntax gate in `main()`; prints `<n> director(y|ies), <size> MB` plus one path per line; deletes only with `--yes`; exits 0 without starting a run.
  - `_collect_suite_temp_prefixes` collects `prefix="..."` literals from `tests/*.py` (temp/fixture calls only, never bare `along`) plus base and migrated legacy prefixes so `--clean-temp` still finds old leftovers after Steps 2 and 4.
  - `_dir_size_bytes` does not follow symlinks (`followlinks=False`, skips `os.path.islink`).
- `tests/test_test_runner.py` added 3 tests:
  - `test_leak_check_fails_on_hermetic_leftover`
  - `test_leak_check_notice_for_legacy_leftover`
  - `test_clean_temp_without_yes_deletes_nothing`
- Targeted tests: `tests/test_test_runner.py` (29 tests) passed in 14.547s.
- Typography: pure ASCII.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_test_runner.py: 29 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [git grep: finish_run callers updated in test.py and test_testenv.py; conftest.py ignores return value]
- Documentation Parity: SKIPPED (Step 5 covers docs)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-4

#### Review: Step 4 - Migrate the measured leakers

##### Checks
- Migrated all 10 measured leaking test files (plus `tests/hermetic.py` in Step 2 = 11 files total) to `hermetic.temp_dir(self, ...)` / `hermetic.make_repo_fixture(..., test=self)`:
  - `tests/test_parallel_closeout.py`: `LedgerFixture`, `GitFixture`, `test_head_tree_hash_none_without_commits`, `TestReopenAndDoctor`, `TestCloseoutScenario` (kept `self.env.stop()`).
  - `tests/test_worktree.py`: `TestWorktreeIsolation`, `test_01`, `test_08`, `test_17`, `test_21`, `TestWorktreeLifecycleHardening` (kept `os.chdir` + `unlink_environment` in `tearDown` and left line 318 `.git/worktrees` scenario removal untouched).
  - `tests/test_test_runner.py`: all `mkdtemp`/`TemporaryDirectory` sites including Step 3 probe helpers.
  - `tests/test_destructive_command.py`: kept `os.path.realpath(...)` wrapper around `hermetic.temp_dir`.
  - `tests/test_entity_reference_integrity.py`: `_ErRepo` and `TestMigrationMilestones`.
  - `tests/test_lint_unstaged.py`: `TestLintUnstagedAndDoctorSubprojects`.
  - `tests/test_session_records.py`: `RecordFixture`, `ArchiveFixture`, `TestSessionRecordAppendOnly` (kept `self.env.stop()`; left scenario `shutil.rmtree(self.sdir)` untouched).
  - `tests/test_git_gate_enforcement.py`: `TestGitHooksEndToEnd`.
  - `tests/test_wrap_engine_writes.py`: `_GitRepo` and `TestRetiredGateArtifacts` (kept `os.path.realpath(...)`).
  - `tests/test_shell_classification.py`: `_GitFixture` (kept env restoration).
- Zero test assertions or expected values were modified.
- Targeted tests (11 files including `tests/test_workspace_containment.py` via `-n auto`):
  - 313 passed, 1 skipped, 44 subtests passed in 126.50s.
  - No `Leak check` error and no `[Notice]` output.
  - `%TEMP%` `along*` count: 23262 before, 23262 after (`along-test-run-*`: 0).
- Fix Loop (retry 1/2): The Wrap Quality Gate full run (2490 passed, 20 skipped, meta_suite 3 passed) caught 18 real `along-test-*` leftovers created by `make_repo_fixture()` + `shutil.rmtree(..., ignore_errors=True)` in 4 additional files:
  - `tests/test_daemon_subprocess_pool.py` (`along-test-subproc-pool-`, line 76/88 -> `test=self`, dropped `rmtree`)
  - `tests/test_runtime_adapters.py` (`along-test-porcelain-`, line 836/841 -> `test=self`, dropped `tearDown`)
  - `tests/test_issue_stub_validation.py` (`along-test-fixture-`, line 214/220 -> `test=self`, dropped `tearDown`, removed from `LEGACY_RMTREE_IGNORE_ERRORS` in `tests/test_zz_hermetic_suite.py`)
  - `tests/test_lifecycle_wrap.py` (`along-test-fixture-`, line 46/62 -> `test=self`, dropped `tearDown`)
  Targeted verification across those 4 files (`-n auto`) passed: 122 passed, 1 skipped, 3 subtests passed, zero `Leak check` errors.
- Typography: pure ASCII.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [11 files, -n auto: 313 passed, 1 skipped, 44 subtests passed; TEMP along* 23262 -> 23262]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: DEGRADED (PASS) [test-only edits across the 10 D4 test files]
- Documentation Parity: SKIPPED (Step 5 covers docs)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-5

#### Review: Step 5 - Ratchet and docs

##### Checks
- `tests/test_zz_hermetic_suite.py`:
  - Added module-level `LEGACY_RMTREE_IGNORE_ERRORS: frozenset[str]` (102 legacy files after removing `tests/test_issue_stub_validation.py` during Step 4 Fix Loop; generated directly by running `test_04_temp_cleanup_uses_hermetic_helper` once with an empty set; none of `tests/hermetic.py` or the migrated files are listed).
  - Added `test_04_temp_cleanup_uses_hermetic_helper` scanning `tests/*.py` via AST for `shutil.rmtree(..., ignore_errors=True)` or `rmtree(x, True)` with the exact required message.
- `.along/scripts/test.py`:
  - Added `TestSuiteLeavesTheRepositoryAlone("test_04_temp_cleanup_uses_hermetic_helper")` to `meta_suite` in the xdist path so `test_04` executes in the default parallel full run as well (since `conftest.py` deselects `test_zz_hermetic_suite` under xdist).
- `docs/topic--setup-and-workflow.md`:
  - Extended `### Test isolation` with `<run_root>/tmp` redirection, `sweep_stale_runs`, `hermetic.temp_dir`, `hermetic.along_home`, `HermeticTestCase`, `make_repo_fixture(..., test=self)`, `hermetic.rmtree`, the `RunReport` leak check, the `test_04` ratchet, and `--clean-temp [--yes]`.
- Targeted tests: `tests/test_zz_hermetic_suite.py` (4 tests) passed in 0.596s.
- Typography: pure ASCII.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_zz_hermetic_suite.py: 4 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [meta_suite updated to include test_04; docs updated]
- Documentation Parity: EXECUTED (PASS) [docs/topic--setup-and-workflow.md]
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS
