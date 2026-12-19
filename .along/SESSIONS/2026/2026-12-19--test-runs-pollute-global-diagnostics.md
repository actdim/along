---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: test-runs-pollute-global-diagnostics
agent: antigravity
branch: main
commit: 9d16384b
summary: 'Implemented run-scoped hermetic test isolation (alongkit.testenv.start_run/finish_run/seed_home/rmtree_robust/checkout_root/refuses_repo_write), wired .along/scripts/test.py and tests/conftest.py (plus hermetic.rmtree and isolated_home under run root), switched alongkit.diagnostics to call-time _dirs() with real-home refusal guard and metadata.environment=test tagging, added alongkit.hooks.config.record_audit_entry checkout-write guard, added along feedback clear --synthetic [--dry-run] with SYNTHETIC_FINGERPRINTS and per-fingerprint counts, and updated CLI and setup docs. Also fixed two latent non-hermetic tests exposed by isolated ALONG_HOME (tests/test_hook_activation.py::test_no_state_dir_goes_to_global_diagnostics and tests/test_hooks_dsh.py::test_install_global_dsh_hooks) without weakening assertions. Automated tests, lint, sanitize, and kb-sync pass without touching real ~/.along. Operator-only manual host cleanup/check commands (not executed by agent): along feedback list; along feedback clear --synthetic --dry-run; along feedback clear --synthetic.'
issues_advanced: []
issues_completed: [bug--test-runs-pollute-global-diagnostics]
decisions: []
files: [.along/ISSUES/bug--test-runs-pollute-global-diagnostics.md, .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md, .along/scripts/test.py, docs/topic--cli-reference.md, docs/topic--setup-and-workflow.md, scripts/along_feedback.py, scripts/alongkit/diagnostics.py, scripts/alongkit/hooks/config.py, scripts/alongkit/testenv.py, tests/conftest.py, tests/hermetic.py, tests/test_feedback.py, tests/test_hook_activation.py, tests/test_hook_audit_guard.py, tests/test_hooks_dsh.py, tests/test_test_runner.py, tests/test_testenv.py]
---

# Session: Test runs pollute global diagnostics

## Summary
Implemented run-scoped hermetic test isolation (alongkit.testenv.start_run/finish_run/seed_home/rmtree_robust/checkout_root/refuses_repo_write), wired .along/scripts/test.py and tests/conftest.py (plus hermetic.rmtree and isolated_home under run root), switched alongkit.diagnostics to call-time _dirs() with real-home refusal guard and metadata.environment=test tagging, added alongkit.hooks.config.record_audit_entry checkout-write guard, added along feedback clear --synthetic [--dry-run] with SYNTHETIC_FINGERPRINTS and per-fingerprint counts, and updated CLI and setup docs. Also fixed two latent non-hermetic tests exposed by isolated ALONG_HOME (tests/test_hook_activation.py::test_no_state_dir_goes_to_global_diagnostics and tests/test_hooks_dsh.py::test_install_global_dsh_hooks) without weakening assertions. Automated tests, lint, sanitize, and kb-sync pass without touching real ~/.along. Operator-only manual host cleanup/check commands (not executed by agent): along feedback list; along feedback clear --synthetic --dry-run; along feedback clear --synthetic.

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

#### Execution Trace: test-runs-pollute-global-diagnostics
- 2026-12-18T23:58:10Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-18T23:59:16Z step 1: pending -> in-progress
- 2026-12-18T23:59:37Z edit scripts/alongkit/testenv.py
- 2026-12-18T23:59:38Z edit tests/test_testenv.py
- 2026-12-18T23:59:57Z step 1: in-progress -> passed
- 2026-12-19T00:00:01Z step 2: pending -> in-progress
- 2026-12-19T00:00:38Z edit scripts/alongkit/diagnostics.py
- 2026-12-19T00:00:39Z edit scripts/along_feedback.py
- 2026-12-19T00:00:40Z edit tests/test_feedback.py
- 2026-12-19T00:01:06Z step 2: in-progress -> passed
- 2026-12-19T00:01:10Z step 3: pending -> in-progress
- 2026-12-19T00:01:33Z edit scripts/alongkit/diagnostics.py
- 2026-12-19T00:01:34Z edit scripts/along_feedback.py
- 2026-12-19T00:01:35Z edit tests/test_feedback.py
- 2026-12-19T00:01:36Z edit docs/topic--cli-reference.md
- 2026-12-19T00:01:54Z step 3: in-progress -> passed
- 2026-12-19T00:01:58Z step 4: pending -> in-progress
- 2026-12-19T00:02:45Z edit scripts/alongkit/testenv.py
- 2026-12-19T00:02:46Z edit scripts/alongkit/hooks/config.py
- 2026-12-19T00:02:47Z edit .along/scripts/test.py
- 2026-12-19T00:02:48Z edit tests/conftest.py
- 2026-12-19T00:02:49Z edit tests/hermetic.py
- 2026-12-19T00:02:50Z edit tests/test_test_runner.py
- 2026-12-19T00:02:51Z edit tests/test_hook_audit_guard.py
- 2026-12-19T00:02:52Z edit docs/topic--setup-and-workflow.md
- 2026-12-19T00:03:32Z edit tests/test_hook_audit_guard.py
- 2026-12-19T00:03:48Z step 4: in-progress -> passed
- 2026-12-19T00:04:21Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md (x2)
- 2026-12-19T00:04:32Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics.md
- 2026-12-19T00:07:41Z test FAIL (Wrap Quality Gate)
- 2026-12-19T00:08:08Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'test-runs-pollute-global-diagnostics' runs the along-team step loop, but no step is in progress, so 'tes... (x2)
- 2026-12-19T00:08:12Z step 4: passed -> in-progress
- 2026-12-19T00:08:19Z resolved denial d-9d1bcf [team_step_active] by retry
- 2026-12-19T00:08:19Z edit tests/test_hook_activation.py
- 2026-12-19T00:08:20Z resolved denial d-9ab57c [team_step_active] by retry
- 2026-12-19T00:08:20Z edit tests/test_hooks_dsh.py
- 2026-12-19T00:08:39Z step 4: in-progress -> passed
- 2026-12-19T00:11:54Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: `alongkit.testenv` (shared hermetic run fixture)

- Files reviewed: `scripts/alongkit/testenv.py`, `tests/test_testenv.py`
- Scope check: implements `RUN_ROOT_ENV`, `RUN_PREFIX`, `TestRun`, `start_run`, `finish_run`, `seed_home`, `rmtree_robust` per plan D1 and Step 1. Library-module guard present; no module-level `hostconfig` import; does not read, copy, stat, or write real `~/.along`.
- Note: `from . import repo` is ready for Step 4 (`refuses_repo_write`).
- Verification: `tests/test_testenv.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q` -> 105 tests passed, canonical path and exception handling gates clean.

VERDICT: PASS

### Review step-2

#### Step 2 Review: Lazy diagnostics paths, test-runner guard, environment tag

- Files reviewed: `scripts/alongkit/diagnostics.py`, `scripts/along_feedback.py`, `tests/test_feedback.py`
- Scope check: added `_INITIAL_*` constants and `_dirs()` resolving `(diagnostics, events, export, report)` at call time while honoring module constant overrides. Updated all `DiagnosticsStore` methods, `FileTransport.send`, and `along_feedback.py` `record` output to use `_dirs()`. Added fail-safe real-home refusal guard in `DiagnosticsStore.record_incident` (runs before `ConfigManager.load_config` so real `~/.along` is never touched) with exact `[Warning]` text, plus `metadata.environment = "test"` stamp when `ALONG_TEST_RUNNER` is set (without mutating caller `extra_metadata`).
- Existing constant-override tests in `TestAlongFeedbackEngine` untouched and passing.
- Verification: `tests/test_feedback.py tests/test_kb_search.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q` -> 144 tests passed; guard also verified live catching `test_kb_search.py` before Step 4 wires `testenv.start_run()`.

VERDICT: PASS

### Review step-3

#### Step 3 Review: `along feedback clear --synthetic`

- Files reviewed: `scripts/alongkit/diagnostics.py`, `scripts/along_feedback.py`, `tests/test_feedback.py`, `docs/topic--cli-reference.md`
- Scope check: added `SYNTHETIC_FINGERPRINTS` and `synthetic_fingerprint()`, `DiagnosticsStore.clear_incidents_with_counts()` (single pass, no writes/report regeneration on `dry_run=True`, single `update_report()` call at end when clearing), and `DiagnosticsStore.clear_incidents(all_status=False, synthetic_only=False, dry_run=False) -> int`. Added `--synthetic` and `--dry-run` flags and per-fingerprint output to `along_feedback.py`, and documented them in `docs/topic--cli-reference.md`.
- Note: handler uses `clear_incidents_with_counts()` when `--synthetic` is set so per-fingerprint counts are computed in the same pass without an extra directory scan or race window while preserving the `int` return contract of `clear_incidents()`.
- Verification: `tests/test_feedback.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q` -> 122 tests passed, canonical path and exception handling gates clean.

VERDICT: PASS

### Review step-4

#### Step 4 Review: Runner and pytest bootstrap use the run fixture (+ audit guard)

- Files reviewed: `scripts/alongkit/testenv.py`, `scripts/alongkit/hooks/config.py`, `.along/scripts/test.py`, `tests/conftest.py`, `tests/hermetic.py`, `tests/test_test_runner.py`, `tests/test_hook_audit_guard.py`, `tests/test_hook_activation.py`, `tests/test_hooks_dsh.py`, `docs/topic--setup-and-workflow.md`
- Scope check:
  - Added `checkout_root()` and `refuses_repo_write()` to `alongkit.testenv`.
  - Guarded `alongkit.hooks.config.record_audit_entry()` with lazy `testenv.refuses_repo_write(repo_root)`.
  - Wired `testenv.start_run()` / `try...finally: testenv.finish_run(run)` in `.along/scripts/test.py` `main()` and moved pytest `--basetemp` under `run.root/pytest`.
  - Wired `testenv.start_run()` / `config.add_cleanup(lambda: testenv.finish_run(run))` in `tests/conftest.py` `pytest_configure` when `ALONG_TEST_RUN_ROOT` is unset.
  - Re-exported `rmtree = testenv.rmtree_robust` in `tests/hermetic.py` and placed `isolated_home()` under `ALONG_TEST_RUN_ROOT` when set.
  - Added `test_runner_points_along_home_into_run_root` in `tests/test_test_runner.py` (uses a temp module loaded via `PYTHONPATH` so `REPO_ROOT/tests/` is untouched).
  - Added `tests/test_hook_audit_guard.py` (creates `.along/ISSUES` matching `repo.is_installed()` and `tests/test_hooks_audit_scrubbing.py`).
  - Documented "Test isolation" in `docs/topic--setup-and-workflow.md`.
  - Fixed two latent non-hermetic tests exposed by `ALONG_HOME` isolation in the Wrap Quality Gate (without weakening any assertion):
    - `tests/test_hook_activation.py` (`test_no_state_dir_goes_to_global_diagnostics`): pop `ALONG_HOME` when testing the `HOME` -> `~/.along` fallback.
    - `tests/test_hooks_dsh.py` (`test_install_global_dsh_hooks`): provide a fake `ALONG_HOME/bin/along_hook.py` fixture inside `self.tmp` instead of relying on the developer's real `~/.along/bin/along_hook.py`.
- Verification:
  - First full-suite Wrap Quality Gate (task-120): 2476/2498 passed, 20 skipped, 2 failed (the two tests fixed above).
  - Targeted re-run: `tests/test_hook_activation.py tests/test_hooks_dsh.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q` -> 158 tests passed, canonical path and exception handling gates clean.

VERDICT: PASS
