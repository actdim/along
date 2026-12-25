# Plan: affected-mode runner test without a nested run on the live checkout

Issue: `bug--affected-mode-test-live-tree` (priority medium).
Execution Mode: Direct (one test file, one test method).
Worktree: `.along/worktrees/affected-mode-test-live-tree`, branch `along/affected-mode-test-live-tree`.

## 1. Current state
- `tests/test_test_runner.py::TestTestRunnerSubprocessExecution::test_affected_mode_runs_subset_for_changed_test_and_probe` spawns `.along/scripts/test.py` in `ALONG_TEST_MODE=affected` on the live repository. The nested run executes the real affected set, which always includes `GUARD_TESTS` (`tests/test_alongkit.py`, `tests/test_zz_hermetic_suite.py`). Those compare and scan the whole checkout, so a concurrent edit fails the test. Reproduced on 2026-12-24 (see the issue).
- The file-to-test mapping is already covered in-process by `TestAffectedModeResolution` (changed test, probe file, runner hook, docs, script graph, fallback, worktree prefix). What the subprocess test adds is the wiring in `main()`: env var -> `_read_attributed_files` -> `_resolve_affected_tests` -> `-> [affected] Running ...` -> the suite is loaded from those targets -> the run is recorded as `affected`.
- `TestAffectedModeResolution.test_main_fallback_prints_unmapped_file_and_records_full` already drives `test_runner.main()` in-process with mocks (`syntax_gate`, `TimingTestRunner.run`, `testruns.tree_hash`, `testruns.record_run`, `ALONG_NO_XDIST=1`). The fix reuses that pattern.

## 2. Change
1. Replace the body of `test_affected_mode_runs_subset_for_changed_test_and_probe` (same name, so history and logs stay searchable) and move it into `TestAffectedModeResolution`, next to the fallback test:
   - Write the same attributed file (`.along/ISSUES/debt--test-runner-affected-mode.md`, `tests/conformance/acp_probe.py`, `tests/test_cli_chdir.py`) to a temp file.
   - Run `test_runner.main()` with `sys.argv = [TEST_SCRIPT, "-q"]`, env `ALONG_TEST_MODE=affected`, `ALONG_ATTRIBUTED_FILES=<file>`, `ALONG_NO_XDIST=1`.
   - Mock `gates.syntax_gate`, `TimingTestRunner.run` (fake successful result), `testruns.tree_hash`, `testruns.record_run`, and wrap `_load_targets_suite` with a mock that returns a fake suite and records its targets. No test module is loaded or run, so nothing reads the live working tree.
   - Assert: exit code 0; output has `-> [affected] Running ` and no `falling back to full suite`; the targets passed to `_load_targets_suite` include `tests/test_acp_probe_logger.py`, `tests/test_cli_chdir.py`, `tests/test_alongkit.py`, `tests/test_zz_hermetic_suite.py`; `unittest.TestLoader.discover` is not called; `record_run` gets `mode="affected"`.
2. No change to `.along/scripts/test.py`, `GUARD_TESTS` or `tests/test_zz_hermetic_suite.py`: the guards stay in real affected runs, where the outer run owns the working-tree check.

## 3. Verification
- `python .along/scripts/test.py tests/test_test_runner.py -q`: green.
- REQ-3: loop the test while a tracked file in the worktree is edited and restored (a scratch line appended to and removed from a test-free doc). It must pass on every iteration.
- Full suite in the worktree (`python .along/scripts/test.py -q`) before wrap. Failures not caused by this change are reported and filed, not fixed here.

## 4. Close
- Commit via `/along-commit` on `along/affected-mode-test-live-tree`, merge with `along worktree merge affected-mode-test-live-tree` after the user's yes.
- `along wrap affected-mode-test-live-tree --summary "..." --no-decisions`.

## Revision 2 (2026-12-25T16:07:48Z, along plan revise)

Reason: worked in main instead of a worktree; close without worktree merge

Work ran in the main checkout, not in a worktree (the earlier worktree was removed on 2026-12-24 before any code change; git history and reflog show no implementation). Close: commit via `along commit` on `main`, then `along wrap`; no worktree merge. The test change itself is as planned (2.1), verified with a tracked file (`.along/GLOSSARY.md`) edited and restored in a loop during two runs.
