# Plan: Fix Linux CI Runner Crash in `kill_process_tree` and Settle README Provenance Drift

Execution Mode: Direct
Verify Policy: required

## Changes
1. `scripts/alongkit/proc.py`:
   - In `kill_process_tree()` POSIX branch: compare `pgid = os.getpgid(pid)` against `os.getpgid(0)`. Only call `os.killpg(pgid, sig)` when `pgid != os.getpgid(0)`; otherwise call `os.kill(pid, sig)` so the caller / CI runner process group is never killed.
   - Guard `popen.poll()` with `hasattr(popen, "poll")` and fall back to `os.kill(pid, 0)` when `popen` is an `int`.
2. `tests/test_webdev_bootstrap.py`:
   - Pass `**alongkit.proc.spawn_group_kwargs()` when spawning the dummy python process in `test_browser_process_close_purges_temp_profile`.
   - Add a hermetic unit test verifying `kill_process_tree()` on POSIX never calls `os.killpg` when `pgid == os.getpgid(0)`.
3. Settle `README.md` provenance drift for `v4.9.5`:
   - Run `along kb-sync --accept-drift docs/topic--architecture.md README.md --no-doc-impact "Version bump v4.9.5 in README.md"`
   - Run `along kb-sync --accept-drift docs/topic--setup-and-workflow.md README.md --no-doc-impact "Version bump v4.9.5 in README.md"`
4. Verify with `along gates check --ci --no-links` and `along test`, wrap, commit, and push to confirm CI goes green.
