---
protocol: along
protocol_version: "4.9.1"
slug: ci-stabilization-and-gate-unification
title: "Unify process reaping, index-scoped commit gates, release provenance, and CI test execution"
type: bug
status: done
completed: 2026-12-06
priority: high
created: 2026-12-05
updated: 2026-12-06
agent: antigravity
tags: [ci, linux, gates, proc, release, tests]
blocked_by: []
related: [bug--ci-linux-killpg-provenance-drift, bug--wrap-commit-and-antigravity-hooks]
plan_status: approved
---

# Unify process reaping, index-scoped commit gates, release provenance, and CI test execution

## Problem

GitHub Actions CI run `47526157847` (`7f77c36`) and an audit of over 20 CI/test/gate bugfixes from the past month (`2026-11-05` to `2026-12-05`) exposed both immediate CI failures and systemic architectural divergence between local engines and CI:

1. **POSIX zombie reaping & tripled process-liveness logic (`ubuntu-latest` Python 3.10-3.13 failure)**:
   - `tests/test_webdev_services.py::TestWebdevServicesLifecycle::test_serve_up_and_down_lifecycle` fails at `self.assertFalse(services.is_pid_alive(pid))`. `serve_up()` spawns a child without retaining its `Popen` handle (and leaks `log_file` descriptor on success); `serve_down()` signals it by integer PID without reaping (`os.waitpid(pid, os.WNOHANG)`), leaving a POSIX zombie (`Z`) that `os.kill(pid, 0)` reports as alive.
   - Process liveness and teardown are duplicated across three divergent implementations (`alongkit.proc`, `alongkit.daemon`, `alongkit.webdev.services`), with `services.py` mishandling `PermissionError` (`EPERM`) and Windows `CloseHandle` cleanup, while `test_webdev_bootstrap.py` spawns an unnecessary real sleeping Python process for a unit mock test.
2. **Dirty working-tree leakage into `.along/ISSUES.md` & split pre-commit gate funnel (`Typography and links` failure)**:
   - Commit `3536cae` failed `[gate: projection-protection]` on CI because `along wrap` compiled `.along/ISSUES.md` from the dirty working tree (including untracked `feat--webdev-dashboard-visual-testing.md`) and `scripts/along_commit.py` executes a partial hand-rolled subset of checks that omits `gitgates.check_pre_commit()` (`check_projections(..., "index")`, `repochecks`, `rule_packs`, `doc_routing`, `commit_no_conflict_markers`, `anti_stub_injection`, `canonical_paths`). Currently, additional uncommitted issue moves on disk (`feat--local-llm-micro-orchestrator`, `feat--webdev-nl-local-runner`) would also corrupt `.along/ISSUES.md` unless projections are compiled strictly from the Git index.
3. **Deterministic post-release `[gate: provenance-drift]` breakage on every version bump**:
   - Releases `v4.9.3`, `v4.9.4`, and `v4.9.5` each broke CI immediately after release because `scripts/along_version_bump.py` runs preflight before mutations, rewrites version strings in `README.md` without settling `README.md` provenance hashes in `docs/topic--*.md`, and invokes raw `git commit` without post-staging gate verification.
4. **Local vs CI test-runner divergence & single-shot external DNS flake in Docker CI**:
   - `.github/workflows/tests.yml` runs sequential `unittest` without `pytest-xdist`, whereas local workflows use `pytest-xdist` (`-n=auto`), which in turn skipped `test_02` and `test_03` of `tests/test_zz_hermetic_suite.py` due to module-level xdist deselection.
   - `tests/test_docker_image_integration.py` executes single-shot live external DNS/HTTPS probes (`getent hosts github.com`, `curl https://api.anthropic.com`, `curl https://example.org`) without bounded retries, failing on transient GitHub runner DNS blips.

## Requirements

- REQ-1: `alongkit.proc` MUST provide canonical `reap_child(pid)` and `is_pid_alive(pid)` helpers that reap exited child processes via `os.waitpid(pid, os.WNOHANG)`, treat Linux `/proc/<pid>/stat` states `'Z'` and `'X'` as dead, treat POSIX `PermissionError` on live processes as alive, close Windows `OpenProcess` handles inside `try/finally`, and reap killed targets in `kill_process_tree()` after both `SIGTERM` and `SIGKILL`.
- REQ-2: `alongkit.daemon` and `alongkit.webdev.services` MUST delegate `is_pid_alive` to `alongkit.proc.is_pid_alive` without duplicate definitions, and `services.serve_up()` MUST close the parent `log_file` descriptor immediately after `subprocess.Popen()` spawns.
- REQ-3: `tests/test_webdev_bootstrap.py::TestBrowserProcessTeardown::test_browser_process_close_purges_temp_profile` MUST verify `BrowserProcess.close()` using mocked `Popen` and `proc.kill_process_tree` without spawning a real sleeping OS process.
- REQ-4: `alongkit.gitgates` MUST provide `sync_index_projections(repo_root, roots)` that compiles tracked `.along/ISSUES.md`, `.along/DECISIONS.md`, and `.along/CONSTRAINTS.md` inside a throwaway Git-index snapshot and writes updated blobs directly into the Git index without modifying or deleting untracked or unstaged working-tree files.
- REQ-5: `scripts/along_commit.py` MUST invoke `gitgates.sync_index_projections()`, `gitgates.check_pre_commit()`, and `gitgates.check_message()` on the staged index before `git commit` when `--no-verify` is false.
- REQ-6: `scripts/along_version_bump.py` MUST settle provenance hashes via `provenance.accept()` inside the active `FileTransaction` for files mechanically modified by `bump_along_dev_repo()` and MUST verify staged diff, repo-state, and provenance gates in `create_release_commit()` before `git commit` when `--no-verify` is false.
- REQ-7: `.along/scripts/test.py` and `.github/workflows/tests.yml` MUST execute full and `--unit` suite runs via `pytest-xdist` (`-n=auto`) when `pytest-xdist` is installed (preserving `-n=0` / `ALONG_NO_XDIST=1` and targeted `unittest` fallback) and MUST execute `test_02` and `test_03` of `tests/test_zz_hermetic_suite.py` after parallel full runs.
- REQ-8: `tests/test_docker_image_integration.py` MUST apply bounded retries to allowlisted external DNS (`getent hosts github.com`) and HTTPS (`curl`) probes while keeping unauthorized egress drop assertions unretried and strict.

## Acceptance Criteria

- [x] `alongkit.proc.is_pid_alive()` and `alongkit.proc.kill_process_tree()` reap POSIX zombie children, report Linux `'Z'`/`'X'` states as dead, preserve `PermissionError -> True`, and are reused by `alongkit.daemon` and `alongkit.webdev.services`.
- [x] `services.serve_up()` closes the parent `log_file` handle immediately after spawning the child process, and `test_webdev_bootstrap.py` uses hermetic mocks instead of a real `sleep(30)` subprocess.
- [x] `along_commit.py` recompiles tracked `.along/` projections strictly from the Git index and enforces `gitgates.check_pre_commit()` + `gitgates.check_message()`, leaving untracked and unstaged `.along/ISSUES/` files on disk untouched while producing a CI-clean `.along/ISSUES.md` in `HEAD`.
- [x] `along_version_bump.py` updates `README.md` provenance hashes in `docs/topic--*.md` transactionally during dev-repo bumps (rolling them back on abort) and verifies staged release gates prior to `git commit`.
- [x] `.github/workflows/tests.yml` installs `pytest` + `pytest-xdist`, `.along/scripts/test.py` defaults full/unit runs to `-n=auto` when `xdist` is present while executing `test_zz_hermetic_suite` `test_01..test_03`, and existing `test_test_runner.py` / `test_integration_registry.py` contracts pass unchanged.
- [x] `test_docker_image_integration.py` retries transient DNS/HTTPS lookups on allowlisted targets without weakening blocked-egress checks.
- [x] Full automated test suite and `along gates check --ci --no-links` (verified in a clean checkout of `HEAD`) pass with zero violations.
