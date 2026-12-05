---
protocol: along
protocol_version: "4.9.1"
slug: ci-linux-killpg-provenance-drift
type: bug
status: done
completed: 2026-12-05
priority: high
created: 2026-12-05
updated: 2026-12-05
agent: antigravity
tags: [ci, linux, proc, docs]
blocked_by: []
related: []
plan_status: approved
---

# Fix Linux CI runner crash in kill_process_tree and settle README provenance drift

GitHub Actions CI run `47441345848` (`Tests` on `4b79350`) failed with 5 errors from 2 root causes:

1. **All 4 `ubuntu-latest` Python jobs crashed with `The hosted runner lost communication with the server`**:
   - `tests/test_webdev_bootstrap.py` (`test_browser_process_close_purges_temp_profile`) spawns `subprocess.Popen(...)` without `start_new_session=True`, so the child inherits the test runner / GitHub Actions runner process group (`pgid`).
   - `alongkit.proc.kill_process_tree()` on POSIX unconditionally calls `os.killpg(os.getpgid(pid), SIGTERM/SIGKILL)` without checking if `pgid == os.getpgid(0)`, terminating the entire CI runner process group on Linux. (Windows uses `taskkill /T /F /PID`, so all 4 `windows-latest` jobs passed.)
   - Additionally, `kill_process_tree()` calls `popen.poll()` on POSIX even when `popen` is an `int` PID.
2. **`Typography and links` job failed on `[gate: provenance-drift]`**:
   - Release `v4.9.5` updated the version in `README.md` (`6ead80ea` -> `a8f71475`), leaving `docs/topic--architecture.md` and `docs/topic--setup-and-workflow.md` with stale `README.md` provenance hashes.

## Requirements
- REQ-1: `alongkit.proc.kill_process_tree()` on POSIX MUST refuse `os.killpg()` when `pgid == os.getpgid(0)` and fall back to signaling only `pid` (`os.kill(pid, ...)`), and MUST handle integer `pid` arguments without `AttributeError`.
- REQ-2: `tests/test_webdev_bootstrap.py` MUST spawn its dummy process with `alongkit.proc.spawn_group_kwargs()`.
- REQ-3: `docs/topic--architecture.md` and `docs/topic--setup-and-workflow.md` MUST have their `README.md` provenance hashes settled for `v4.9.5` so `along gates check --ci --no-links` passes cleanly.

## Acceptance Criteria
- [x] `kill_process_tree()` guards against `pgid == os.getpgid(0)` and supports `int` PIDs on POSIX.
- [x] `tests/test_webdev_bootstrap.py` spawns its dummy process in a new process group and unit tests verify the `pgid == own_pgid` safety guard.
- [x] `along gates check --ci --no-links --range b44a136..HEAD` passes with 0 violations.
- [x] Automated test suite passes cleanly.
