# Plan: Unify Process Reaping, Index-Scoped Commit Gates, Release Provenance, and CI Test Execution

Execution Mode: Role-Based (along-team)
Verify Policy: required

## Summary

Eliminate both the active GitHub Actions CI failures from run `47526157847` (`7f77c36`) and the underlying architectural split-brain that caused over 20 CI/gate/test fixes in the last month:
1. Consolidate process liveness and POSIX zombie reaping into `alongkit.proc` (removing duplicate implementations in `daemon.py` and `webdev/services.py`, fixing the `serve_up()` log file descriptor leak, and mocking `Popen` in `test_webdev_bootstrap.py`).
2. Compile `.along/` projections (`ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md`) directly from the Git index during `along_commit.py` and route `along_commit.py` through `gitgates.check_pre_commit()` + `gitgates.check_message()` so dirty working-tree entities never leak into commits and local commits enforce the exact CI gate set without touching untracked/unstaged files on disk.
3. Transactionally settle `README.md` (and `--protocol`) provenance hashes inside `along_version_bump.py` and enforce post-staging gates before `git commit` so releases stop breaking `[gate: provenance-drift]`.
4. Align local and CI test execution onto `pytest-xdist` (`-n=auto`) with complete `test_zz_hermetic_suite` (`test_01..test_03`) coverage, and add bounded network retries to allowlisted probes in `test_docker_image_integration.py`.

## Requirement Traceability Matrix

| ID | STE-CNL Atomic Requirement | Step |
| :--- | :--- | :--- |
| `REQ-1` | `alongkit.proc` MUST provide canonical `reap_child(pid)` and `is_pid_alive(pid)` helpers that reap exited child processes via `os.waitpid(pid, os.WNOHANG)`, treat Linux `/proc/<pid>/stat` states `'Z'` and `'X'` as dead, treat POSIX `PermissionError` on live processes as alive, close Windows `OpenProcess` handles inside `try/finally`, and reap killed targets in `kill_process_tree()` after both `SIGTERM` and `SIGKILL`. | Step 1 |
| `REQ-2` | `alongkit.daemon` and `alongkit.webdev.services` MUST delegate `is_pid_alive` to `alongkit.proc.is_pid_alive` without duplicate definitions, and `services.serve_up()` MUST close the parent `log_file` descriptor immediately after `subprocess.Popen()` spawns. | Step 1 |
| `REQ-3` | `tests/test_webdev_bootstrap.py::TestBrowserProcessTeardown::test_browser_process_close_purges_temp_profile` MUST verify `BrowserProcess.close()` using mocked `Popen` and `proc.kill_process_tree` without spawning a real sleeping OS process. | Step 1 |
| `REQ-4` | `alongkit.gitgates` MUST provide `sync_index_projections(repo_root, roots)` that compiles tracked `.along/ISSUES.md`, `.along/DECISIONS.md`, and `.along/CONSTRAINTS.md` inside a throwaway Git-index snapshot and writes updated blobs directly into the Git index without modifying or deleting untracked or unstaged working-tree files. | Step 2 |
| `REQ-5` | `scripts/along_commit.py` MUST invoke `gitgates.sync_index_projections()`, `gitgates.check_pre_commit()`, and `gitgates.check_message()` on the staged index before `git commit` when `--no-verify` is false. | Step 2 |
| `REQ-6` | `scripts/along_version_bump.py` MUST settle provenance hashes via `provenance.accept()` inside the active `FileTransaction` for files mechanically modified by `bump_along_dev_repo()` and MUST verify staged diff, repo-state, and provenance gates in `create_release_commit()` before `git commit` when `--no-verify` is false. | Step 3 |
| `REQ-7` | `.along/scripts/test.py` and `.github/workflows/tests.yml` MUST execute full and `--unit` suite runs via `pytest-xdist` (`-n=auto`) when `pytest-xdist` is installed (preserving `-n=0` / `ALONG_NO_XDIST=1` and targeted `unittest` fallback) and MUST execute `test_02` and `test_03` of `tests/test_zz_hermetic_suite.py` after parallel full runs. | Step 4 |
| `REQ-8` | `tests/test_docker_image_integration.py` MUST apply bounded retries to allowlisted external DNS (`getent hosts github.com`) and HTTPS (`curl`) probes while keeping unauthorized egress drop assertions unretried and strict. | Step 4 |

## Files to Change

- `scripts/alongkit/proc.py`
- `scripts/alongkit/daemon.py`
- `scripts/alongkit/webdev/services.py`
- `scripts/alongkit/gitgates.py`
- `scripts/along_commit.py`
- `scripts/along_version_bump.py`
- `.along/scripts/test.py`
- `.github/workflows/tests.yml`
- `tests/test_webdev_bootstrap.py`
- `tests/test_webdev_services.py`
- `tests/test_commit.py`
- `tests/test_version_bump.py`
- `tests/test_docker_image_integration.py`

## Implementation Steps (Revision 1 - Baseline)

### Step 1: Consolidate Process Liveness, POSIX Zombie Reaping, and WebDev Process Hygiene (`REQ-1`, `REQ-2`, `REQ-3`)

1. **`scripts/alongkit/proc.py`**:
   - Add `reap_child(pid: Optional[int]) -> bool`:
     - Return `False` on Windows (`os.name == "nt"`) or when `not pid or pid <= 0`.
     - Call `os.waitpid(pid, os.WNOHANG)` inside `try / except (ChildProcessError, OSError)` and return `reaped_pid == pid`.
   - Add `_is_linux_zombie_or_dead(pid: int) -> bool`:
     - Inspect `/proc/{pid}/stat` when it exists; locate `rparen = raw.rfind(")")` (safe against spaces and parentheses in `comm`), read the single-character state token immediately after `") "`, and return `True` when state is in `("Z", "X", "x")`.
   - Add `is_pid_alive(pid: Optional[int]) -> bool`:
     - Return `False` when `not pid or pid <= 0`.
     - Windows (`os.name == "nt"`): query `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)` via `ctypes.WinDLL("kernel32", use_last_error=True)`; if `not handle`, return `ctypes.get_last_error() == 5` (`ERROR_ACCESS_DENIED`); inside `try / finally: kernel32.CloseHandle(handle)`, call `GetExitCodeProcess` and compare against `STILL_ACTIVE` (`259`).
     - POSIX: call `if reap_child(pid): return False`; probe `os.kill(pid, 0)` catching `ProcessLookupError -> False`, `PermissionError -> not _is_linux_zombie_or_dead(pid)`, `OSError -> False`; finally return `not _is_linux_zombie_or_dead(pid)`.
   - Update `kill_process_tree(popen: Any, grace: float = 5.0)` (POSIX branch):
     - In `_is_exited()`: return `popen.poll() is not None` when `hasattr(popen, "poll")`, else `not is_pid_alive(pid)`.
     - After `_send(signal.SIGKILL)` on timeout, poll `_is_exited()` for up to `0.5s` (`0.05s` interval) so `SIGKILL`-terminated children are reaped (`popen.poll()` or `reap_child(pid)`) before `kill_process_tree` returns.
2. **`scripts/alongkit/daemon.py` & `scripts/alongkit/webdev/services.py`**:
   - Replace both standalone `def is_pid_alive` bodies with imports/re-exports of `proc.is_pid_alive` (`from .proc import is_pid_alive` in `daemon.py`; `from ..proc import is_pid_alive` in `webdev/services.py`), preserving `alongkit.daemon.is_pid_alive` and `alongkit.webdev.services.is_pid_alive` module attributes for existing callers and `unittest.mock.patch` targets.
   - In `services.serve_up()`, close `log_file` inside `try / finally` immediately after `subprocess.Popen(...)` returns so the parent process never leaks an open file handle.
3. **`tests/test_webdev_bootstrap.py` & `tests/test_webdev_services.py`**:
   - In `TestBrowserProcessTeardown.test_browser_process_close_purges_temp_profile`, replace the real `subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])` with a `MagicMock` `Popen` + patched `alongkit.proc.kill_process_tree` asserting `(fake_popen, grace=0.5)`, `bp.is_alive()` transition `True -> False`, and temp profile directory deletion.
   - Add unit tests covering POSIX `reap_child`, `/proc/<pid>/stat` `'Z'` zombie detection (including `comm` with spaces/parens), `PermissionError -> True`, post-`SIGKILL` reaping in `kill_process_tree`, and `serve_up()` closing `log_file`.

### Step 2: Index-Scoped Projection Compilation & Unified Pre-Commit Gate Funnel (`REQ-4`, `REQ-5`)

1. **`scripts/alongkit/gitgates.py`**:
   - Keep `check_pre_commit()` strictly read-only (preserving `test_checks_never_mutate_the_working_tree` and raw git hook semantics).
   - Add `sync_index_projections(repo_root: str, roots: Sequence[str]) -> List[str]`:
     - Return `[]` if `not roots`.
     - Create a throwaway directory `tmp = tempfile.mkdtemp(prefix="along-idx-sync-")`.
     - Extract all tracked/staged `.along/` files across `repo_root` (including nested subprojects so `External Children` resolve accurately from the index) into `tmp` via `git ls-files -z` + `git checkout-index -f --prefix=...`.
     - For each `root` in `roots`:
       - Determine candidate projections present in the snapshot (`ISSUES.md` if `<root>/.along/ISSUES/` exists and `<root>/.along/ISSUES.md` exists in snapshot; `DECISIONS.md` and `CONSTRAINTS.md` if `<root>/.along/DECISIONS/` exists).
       - Run `entities.sync_issues_board(ctx)` / `entities.compile_decisions_board(ctx)` / `entities.sync_constraints(ctx)` inside `tmp`.
       - For each target projection whose normalized content differs from the current Git index blob (`_index_reader(repo_root)(rel_proj)`), write the clean blob into Git's object store via `git hash-object -w --stdin` (UTF-8 LF bytes) and update the index entry via `git update-index --add --cacheinfo 100644,<blob_sha>,<rel_proj>` without touching working-tree files.
     - Return the list of repo-relative projection paths updated in the index. Also export `sync_index_projections` in `__all__`.
2. **`scripts/along_commit.py`**:
   - After staging (`staged_files` computed at line 224), when `not parsed.skip_tests`:
     - Call `updated_projs = gitgates.sync_index_projections(repo_root, gitgates.along_roots(staged_files))`; if `updated_projs` is non-empty, refresh `staged_files` from `git diff --cached --name-only`.
     - Keep Step 5b (staged `.along/ISSUES/` stub & completion validation, which is specific to `along_commit.py`).
     - Replace the partial hand-rolled Steps 5, 6, and 7 (`check_entity_references`, `check_session_records`, `check_provenance`) with the single canonical funnel:
       ```python
       violations = (
           gitgates.check_pre_commit(repo_root)
           + gitgates.check_message(final_msg, repo_root, "git")
       )
       ```
       aborting via `_abort(repo_root, ...)` with `gitgates.format_report(violations, "Pre-Commit Quality Gate")` if non-empty.
3. **`tests/test_commit.py`**:
   - Add hermetic tests proving:
     - When untracked `.along/ISSUES/feat--untracked.md` and unstaged moved issues exist in the working tree alongside a wrapped issue, `along_commit.py --paths ...` commits an index-exact `.along/ISSUES.md` that passes `gitgates.check_ci(..., links=False)` in a clean `git archive` checkout while leaving the untracked and unstaged working-tree files completely untouched.
     - `along_commit.py` without `-n` blocks `repochecks` / `conflict_markers` / `commit_issue_binding` violations identically to CI.

### Step 3: Transactional Release Provenance Settlement & Post-Staging Release Gates (`REQ-6`)

1. **`scripts/along_version_bump.py`**:
   - In `bump_along_dev_repo(repo_root, new_toolchain_version, tx, new_protocol_version=None)`:
     - After rewriting version strings in `modified_files` (e.g. `README.md`, `AGENTS.md`, `skills/along-init/protocol.md`), check `provenance.drift_for(repo_root, rel_modified)` when `os.path.isdir(os.path.join(repo_root, "docs"))`.
     - For each drifted `(topic_rel, src_rel, _rec_hash, _actual_hash)`:
       - Call `tx.protect(topic_full)` BEFORE `provenance.accept(repo_root, topic_rel, sources=[src_rel])` so `tx.changed()` automatically includes the updated topic file in `written` and `tx.rollback()` restores it byte-for-byte on any subsequent abort.
       - Append `topic_full` to `modified_files`.
   - In `create_release_commit(..., skip_verify=False)`:
     - After `proc.git(["add", "--", *paths], cwd=repo_root)` and before `proc.git(["commit", "-m", commit_msg], cwd=repo_root)`, when `not skip_verify`:
       - Verify staged diff, repo-state, rule-packs, doc-routing, and provenance over `paths` via `gitgates` (`check_diff` on staged diff of `paths`, `check_repo_state`, `check_rule_packs`, `check_doc_routing`, `check_provenance` using `gitgates._index_reader(repo_root)`). Note: scope checks strictly to `paths` so unrelated unstaged fixtures (e.g. `TestReleaseCommitStagesOnlyItsOwnPaths`) stay isolated.
       - On any violation, unstage `paths` (`proc.git(["reset", "HEAD", "--", *paths], cwd=repo_root)`) and raise `ReleaseAborted(gitgates.format_report(violations, GATE_LABEL))`, triggering full `FileTransaction` rollback.
2. **`tests/test_version_bump.py`**:
   - Add hermetic dev-repo release tests verifying:
     - Bumping toolchain version (`README.md`) automatically settles `sources` provenance hashes in `docs/topic--*.md`, leaves zero `provenance.drift_for` violations, and includes the updated `docs/topic--*.md` in `tx.changed()`.
     - Rolling back `tx` after a simulated downstream failure restores both `README.md` and `docs/topic--*.md` byte-for-byte.

### Step 4: Parallel `pytest-xdist` Alignment in `test.py` + CI & Docker Network Retry Hardening (`REQ-7`, `REQ-8`)

1. **`.along/scripts/test.py`**:
   - Support `-n=0` / `-n 0` or `ALONG_NO_XDIST=1` to explicitly force sequential `unittest`.
   - When `xdist_workers is None` and `not positional_args` and `not is_doc` and `not k_pattern` and `os.environ.get("ALONG_NO_XDIST") != "1"`, automatically set `xdist_workers = "auto"` if `xdist` is importable. (Targeted invocations with `positional_args`, `-k`, or `--doc` keep the fast single-process `unittest` path, preserving all assertions in `tests/test_test_runner.py` and `tests/test_integration_registry.py` without modifying any existing test file.)
   - In the `xdist` completion block for full runs (`not is_unit and not positional_args and not k_pattern and not is_doc`), right after `classify_snapshot_changes(baseline, after, repo_root)` (`test_01`), execute `TestSuiteLeavesTheRepositoryAlone("test_02_no_test_targets_the_repository_root")` and `TestSuiteLeavesTheRepositoryAlone("test_03_no_unapproved_derived_projections_are_tracked")` via `unittest.TextTestRunner` and exit `1` on failure so parallel CI and local runs enforce all three meta-tests of `test_zz_hermetic_suite.py`.
2. **`.github/workflows/tests.yml`**:
   - Add `--with "pytest>=7.0.0" --with "pytest-xdist>=3.5.0"` to the `Test suite (.along/scripts/test.py)` step across the 8-cell `ubuntu-latest` / `windows-latest` x Python `3.10..3.13` matrix.
3. **`tests/test_docker_image_integration.py`**:
   - Add a small helper `_run_with_retry(cmd, attempts=3, delay=2.0)` for `getent hosts github.com` in `test_dns_resolution_and_default_allowlist`, and pass `--retry 3 --retry-delay 2 --retry-all-errors` to `curl` for allowlisted `https://api.anthropic.com` and `https://example.org` in `test_dns_resolution_and_default_allowlist` and `test_extra_egress_allowlist_reachable`.
   - Keep `test_unauthorized_egress_blocked`, `test_direct_external_dns_tunnelling_fails`, and `test_ipv6_filtering_and_blocking` unretried and strict.

## Explicit Scope Boundaries & Deferred Decisions

- **Untracked & Unstaged Working-Tree Files Untouched**: `.along/ISSUES/feat--webdev-dashboard-visual-testing.md`, `.along/ISSUES/feat--webdev-dashboard-visual-testing/`, and uncommitted moves (`feat--local-llm-micro-orchestrator`, `feat--webdev-nl-local-runner`) MUST NOT be modified, staged, or deleted during this issue. Step 2 solves `.along/ISSUES.md` cleanliness in commits purely via Git-index projection compilation.
- **Stopping Git Tracking of `.along/ISSUES.md` Deferred**: Removing `.along/ISSUES.md` from Git tracking across consumer repositories would be a breaking protocol change (`AGENTS.md`, `along_init.py`, `migrate_protocol.py`, `along_merge_driver.py`). Index-scoped compilation in Step 2 eliminates the CI/dirty-tree failure mode immediately without protocol breakage; retiring tracked `ISSUES.md` remains a candidate for a future major protocol ADR if desired.

## Verification Plan

1. **Step-Level Targeted Suites**:
   - Step 1: `python .along/scripts/test.py tests/test_webdev_bootstrap.py tests/test_webdev_services.py tests/test_daemon.py tests/test_alongkit.py`
   - Step 2: `python .along/scripts/test.py tests/test_commit.py tests/test_git_gate_enforcement.py tests/test_verify_policy.py tests/test_gate_friction.py tests/test_lifecycle_wrap.py`
   - Step 3: `python .along/scripts/test.py tests/test_version_bump.py tests/test_release_engine.py tests/test_release_ci_check.py tests/test_provenance.py`
   - Step 4: `python .along/scripts/test.py tests/test_test_runner.py tests/test_integration_registry.py tests/test_zz_hermetic_suite.py tests/test_docker_scripts.py`
2. **Full Suite Parity (Parallel + Sequential)**:
   - Run `python .along/scripts/test.py -q` (verifying automatic `pytest-xdist` `-n=auto` + `test_zz_hermetic_suite` `test_01..test_03`).
   - Run `python .along/scripts/test.py -n=0 -q` (verifying sequential `unittest` fallback).
3. **Wrap & Clean-Checkout CI Gate Proof**:
   - Wrap issue via `along wrap ci-stabilization-and-gate-unification` (auto-commits via the new index-scoped `along_commit.py`).
   - Export `HEAD` via `git archive` into an isolated temp directory, `git init` + commit baseline + `HEAD`, and verify `python scripts/along_exec.py gates check --ci --no-links` exits `0` with zero untracked files present and zero references to `webdev-dashboard-visual-testing` or uncommitted `done/` moves in `HEAD:.along/ISSUES.md`.
   - Confirm `git status` still shows `feat--webdev-dashboard-visual-testing.md` untouched on disk.
