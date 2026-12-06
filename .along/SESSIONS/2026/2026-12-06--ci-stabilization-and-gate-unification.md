---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-06
slug: ci-stabilization-and-gate-unification
agent: antigravity
branch: main
commit: a6c69e0
summary: Unify process reaping, index-scoped commit gates, transactional release provenance, and parallel xdist CI
issues_advanced: []
issues_completed: [bug--ci-stabilization-and-gate-unification]
decisions: []
files: [.along/ISSUES/bug--ci-stabilization-and-gate-unification.md, .along/scripts/test.py, .github/workflows/tests.yml, scripts/along_commit.py, scripts/along_kb_sync.py, scripts/along_version_bump.py, scripts/alongkit/closeout.py, scripts/alongkit/daemon.py, scripts/alongkit/gitgates.py, scripts/alongkit/proc.py, scripts/alongkit/webdev/services.py, tests/test_commit.py, tests/test_docker_image_integration.py, tests/test_version_bump.py, tests/test_webdev_bootstrap.py, tests/test_webdev_services.py]
---

# Session: Unify process reaping, index-scoped commit gates, release provenance, and CI test execution

## Summary
Unify process reaping, index-scoped commit gates, transactional release provenance, and parallel xdist CI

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

### Research

#### Scout Research: `bug--ci-stabilization-and-gate-unification`

##### Target Modules & Findings
1. **Step 1 (`proc.py`, `daemon.py`, `webdev/services.py`, `test_webdev_bootstrap.py`, `test_webdev_services.py`)**:
   - `proc.py` lacks `reap_child` and `is_pid_alive`; `kill_process_tree` does not reap after `SIGKILL` or inspect `/proc/<pid>/stat` `'Z'`/`'X'` states.
   - `daemon.py` and `webdev/services.py` duplicate `is_pid_alive`; `services.serve_up()` leaks `log_file` descriptor on success.
2. **Step 2 (`gitgates.py`, `along_commit.py`, `test_commit.py`)**:
   - `along_commit.py` runs partial checks instead of `gitgates.sync_index_projections()` + `gitgates.check_pre_commit()` + `gitgates.check_message()`.
3. **Step 3 (`along_version_bump.py`, `test_version_bump.py`)**:
   - `bump_along_dev_repo()` modifies `README.md` without settling `provenance.accept()` inside `FileTransaction`; `create_release_commit()` commits without post-staging gate verification.
4. **Step 4 (`.along/scripts/test.py`, `.github/workflows/tests.yml`, `test_docker_image_integration.py`)**:
   - Align full/unit runs onto `pytest-xdist` (`-n=auto`) + run `test_zz_hermetic_suite` `test_02..test_03`, and add bounded retries on allowlisted network probes in `test_docker_image_integration.py`.

### Execution Trace

#### Execution Trace: ci-stabilization-and-gate-unification
- 2026-12-06T12:29:22Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-06T12:29:23Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-12-06T12:32:33Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-12-06T12:32:33Z step 1: pending -> in-progress
- 2026-12-06T12:35:02Z edit scripts/alongkit/proc.py
- 2026-12-06T12:35:03Z edit scripts/alongkit/daemon.py
- 2026-12-06T12:35:04Z edit scripts/alongkit/webdev/services.py
- 2026-12-06T12:35:05Z edit tests/test_webdev_bootstrap.py
- 2026-12-06T12:35:06Z edit tests/test_webdev_services.py
- 2026-12-06T12:36:06Z edit scripts/alongkit/proc.py
- 2026-12-06T12:36:07Z edit tests/test_webdev_bootstrap.py
- 2026-12-06T12:38:21Z step 1: in-progress -> passed
- 2026-12-06T12:38:22Z step 2: pending -> in-progress
- 2026-12-06T12:38:23Z edit scripts/alongkit/gitgates.py
- 2026-12-06T12:38:24Z edit scripts/along_commit.py
- 2026-12-06T12:39:10Z edit tests/test_commit.py (x2)
- 2026-12-06T12:41:52Z edit scripts/along_kb_sync.py
- 2026-12-06T12:45:16Z step 2: in-progress -> passed
- 2026-12-06T12:45:16Z step 3: pending -> in-progress
- 2026-12-06T12:48:29Z edit scripts/along_version_bump.py
- 2026-12-06T12:48:30Z edit tests/test_version_bump.py
- 2026-12-06T12:50:18Z step 3: in-progress -> passed
- 2026-12-06T12:50:19Z step 4: pending -> in-progress
- 2026-12-06T12:50:20Z edit .along/scripts/test.py
- 2026-12-06T12:50:21Z edit .github/workflows/tests.yml
- 2026-12-06T12:50:22Z edit tests/test_docker_image_integration.py
- 2026-12-06T12:52:51Z edit .along/ISSUES/bug--ci-stabilization-and-gate-unification.md
- 2026-12-06T12:52:52Z step 4: in-progress -> passed
- 2026-12-06T12:54:20Z edit .along/scripts/test.py
- 2026-12-06T13:03:18Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'ci-stabilization-and-gate-unification' runs the along-team step loop, but no step is in progress, so 'sc... (x3)
- 2026-12-06T13:03:31Z step 2: passed -> in-progress
- 2026-12-06T13:03:55Z resolved denial d-cd86c5 [team_step_active] by retry
- 2026-12-06T13:03:55Z edit scripts/alongkit/gitgates.py
- 2026-12-06T13:03:56Z resolved denial d-238ba9 [team_step_active] by retry
- 2026-12-06T13:03:56Z edit scripts/along_commit.py
- 2026-12-06T13:03:57Z resolved denial d-aac47f [team_step_active] by retry
- 2026-12-06T13:03:57Z edit scripts/alongkit/closeout.py
- 2026-12-06T13:05:48Z step 2: in-progress -> passed

### Review step-1

---
step: 1
status: passed
---

#### Step 1 Review: Consolidate Process Liveness, POSIX Zombie Reaping, and WebDev Process Hygiene

VERDICT: PASS

##### Audit Notes
- Implemented `reap_child`, `_is_linux_zombie_or_dead`, `is_pid_alive`, and post-`SIGKILL` reaping in `scripts/alongkit/proc.py` (using `getattr(signal, "SIGKILL", 9)` for cross-platform safety).
- Delegated `is_pid_alive` in `scripts/alongkit/daemon.py` and `scripts/alongkit/webdev/services.py` to `alongkit.proc.is_pid_alive`, and closed `log_file` inside `finally:` in `services.serve_up()`.
- Replaced `sleep(30)` subprocess in `tests/test_webdev_bootstrap.py` with hermetic mock and added unit tests for zombie reaping, `/proc/<pid>/stat` parsing, and `log_file` closure (145 tests PASS).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [145 targeted tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: EXECUTED (PASS)
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-2

---
step: 2
status: passed
---

#### Step 2 Review: Unify Commit Gates & Index-Scoped Projection Sync

VERDICT: PASS

##### Audit Notes
- Updated `gitgates._snapshot_from_index` to stream paths via `--stdin -z` and added `sync_index_projections(repo_root, roots)` to compile `ISSUES.md`, `DECISIONS.md`, and `CONSTRAINTS.md` directly into the Git index without clobbering unstaged working-tree edits.
- Unified `scripts/along_commit.py` to run `gitgates.sync_index_projections`, validate active issue stubs from `gitgates._index_reader(repo_root)`, and enforce full `gitgates.check_pre_commit(repo_root) + gitgates.check_message(...)` (deferring projection/provenance sync on intermediate deliverable commits inside `along session close` via `ALONG_CLOSEOUT_DEFER_PROJECTIONS=1` until the final closeout projections commit).
- Fixed legacy `docs/INDEX.md` generation in `scripts/along_kb_sync.py` (line 1316) so repos without `.along/DECISIONS/` emit backtick text instead of a prohibited `../.along/DECISIONS.md` link (`[gate: stable-entry-point]`).
- Added hermetic tests `test_15_index_scoped_projection_sync_ignores_dirty_worktree_issues` and `test_16_unified_pre_commit_blocks_conflict_markers` in `tests/test_commit.py`; verified `test_commit.py`, `test_lifecycle_wrap.py`, `test_git_gate_enforcement.py`, `test_verify_policy.py`, and `test_gate_friction.py` (all PASS).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-4, REQ-5]
- Blast Radius: EXECUTED (PASS)
- Documentation Parity: SKIPPED (internal gate unification)
- Clean Typography: EXECUTED (PASS)

### Review step-3

---
step: 3
status: passed
---

#### Step 3 Review: Transactional Release Provenance Settlement & Post-Staging Release Gates

VERDICT: PASS

##### Audit Notes
- Updated `bump_along_dev_repo` in `scripts/along_version_bump.py` to detect `provenance.drift_for` across modified release files, protect each drifted topic file on `FileTransaction` via `tx.protect`, settle front-matter source hashes via `provenance.accept`, and include updated topic files in `modified_files` / `tx.changed()`.
- Updated `create_release_commit` in `scripts/along_version_bump.py` to enforce post-staging `gitgates` checks (`check_diff`, `check_repo_state`, `check_rule_packs`, `check_doc_routing`, `check_provenance`) scoped strictly to `paths` when `not skip_verify`, unstaging `paths` and raising `ReleaseAborted` on violation so `FileTransaction.rollback()` restores all files byte-for-byte.
- Added hermetic tests `test_toolchain_bump_settles_provenance_and_rolls_back_byte_for_byte` and `test_create_release_commit_post_staging_gate_aborts_and_unstages` in `tests/test_version_bump.py`; verified 61 tests across `test_version_bump.py`, `test_release_engine.py`, `test_release_ci_check.py`, and `test_provenance.py` (all PASS).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [61 targeted tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-6]
- Blast Radius: EXECUTED (PASS)
- Documentation Parity: SKIPPED (internal release engine gate alignment)
- Clean Typography: EXECUTED (PASS)

### Review step-4

---
step: 4
status: passed
---

#### Step 4 Review: Parallel pytest-xdist Alignment & Docker Network Retries

VERDICT: PASS

##### Audit Notes
- Updated `.along/scripts/test.py` to support `-n=0` / `ALONG_NO_XDIST=1` sequential fallback, automatically enable `xdist_workers = "auto"` for full and `--unit` runs when `xdist` is importable, isolate worker temp directories via per-run `--basetemp`, preserve single-process `unittest` for targeted positional/`-k`/`--doc` runs, and execute `TestSuiteLeavesTheRepositoryAlone` `test_02` and `test_03` after parallel full runs alongside `test_01`.
- Added `--with "pytest>=7.0.0" --with "pytest-xdist>=3.5.0"` to `.github/workflows/tests.yml` across the 8-cell matrix.
- Added bounded `_run_with_retry` for `getent hosts github.com` and `--retry 3 --retry-delay 2 --retry-all-errors` for allowlisted `curl` probes in `tests/test_docker_image_integration.py`, keeping blocked-egress assertions strict and unretried.
- Verified 28 tests across `test_test_runner.py`, `test_integration_registry.py`, `test_zz_hermetic_suite.py`, and `test_docker_scripts.py` (all PASS).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [28 targeted tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-7, REQ-8]
- Blast Radius: EXECUTED (PASS)
- Documentation Parity: SKIPPED (internal test runner and CI config)
- Clean Typography: EXECUTED (PASS)
