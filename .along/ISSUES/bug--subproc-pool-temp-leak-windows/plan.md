# Plan: a stopped run leaves no process behind

Execution Mode: Role-Based
Order: 1
Depends on: none
Touches: `scripts/alongkit/proc.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/runner/base.py`, `tests/test_process_tree.py` (new), `tests/test_daemon_subprocess_pool.py`, `docs/topic--autonomous-environment.md`, the ticket; on a temporary branch only: `.github/workflows/diag-subproc-pool.yml`, `scripts/diag_subproc_pool.py`

## Problem & Root Cause

The leak is a symptom. The daemon can report a run as `cancelled` while the command of its stage still runs. The test
only makes this visible, because Windows does not remove a folder that a live process uses as its working directory.

### Confirmed in the CI logs
- 8 of the 133 Windows legs since 2026-12-19 left an `along-test-subproc-pool-*` folder. The three known cases (25 and 27
  December) were red only for this; five earlier ones (19, 22 and 23 December) were hidden behind other failures. No newer
  run has it: the last one with Python jobs is the run for `6c3ba82`.
- In all 8 the run root was removed at the end of the suite. The holder went away by itself, so it is not a permanent
  service or a lost handle of the test process.
- All tests passed each time, so the product's own answer was `cancelled`.

### Confirmed on Linux, 0fa5cea, product code unchanged
- `test_exclusive_issue_lock_rejects_duplicate_and_allows_distinct` is the only test of the class that stops a run with
  a real stage. The stage sleeps 10 s and its working directory is `.along/worktrees/<slug>` inside the fixture.
  `rmtree_robust` retries for about 1 s.
- When the run is stopped at the moment its stage process appears, the stage survives in 14 of 25 tries. `stop_run`
  returns `cancelled` and the worktree is removed under the live process.
- Cause on POSIX: the stage runs in its own session, so only the worker's SIGTERM handler can end it. The handler reads
  `_active_process`, which is set after `Popen` returns (`orchestrator.py:1402`, `:1418`). A signal between the two finds
  nothing to kill. With the signal placed exactly there the stage survives 5 of 5 times.
- An agent has the same gap (`runner/base.py:574`, `:620`): 5 of 5. A stopped agent would go on editing files.

### Inferred for Windows, to be confirmed in Step 1
- `kill_process_tree` runs `taskkill /T /F` once and checks nothing afterwards (`proc.py:583`). The assumption is that
  `taskkill` lists the tree first and ends it after that, so a process started in between is missed.
- With a stand-in for `taskkill` that works this way, 0.1 s between list and kill, the exclusive-lock test left its
  stage running in 5 of 8 runs. The other five tests of the class left nothing in 8 runs each.
- Not supported by the evidence: git or a virus scanner as holder. Those would hit other fixtures as well, while this
  prefix has 8 of the 10 leaked fixtures since 2026-12-19. The two others are one `cancel-tree` folder, which the same file
  removes without a retry, and one `state-lock` folder from another test.

## Design / Decisions
- **Fix the product, not the test.** The leak check, the 10 s stage and the retry time stay as they are.
- **Windows: walk the tree ourselves** with documented calls through `ctypes`, as `process_identity` already does. List
  processes (Toolhelp), open a handle for each member, end parents before children, wait for each, list again, and repeat
  until a list shows no new member. Windows keeps the parent's PID in a child after the parent has died, and an open handle
  keeps that PID from being reused, so a late child is still found.
  - A process created before its supposed parent is not a child: its parent PID was reused. It is never touched.
  - A Job Object was considered. A worker must survive a daemon restart, the job handle would not, and a child can start
    before the worker is assigned to the job.
- **POSIX: hold the signal back** for the few milliseconds between starting a child and registering it, then deliver it.
  A blocked signal mask is no alternative: the child would inherit it.
- **`kill_process_tree` returns the PIDs that are still alive**, an empty list on success. Existing callers ignore the result
  and keep working. `stop_run` does not change here, see "Overlap".
- **If Step 1 shows another holder on Windows**, the work stops there and the plan goes back to the user
  (`along plan rework`).

## Steps

### Step 1: Confirm the cause on Windows
**Files**: temporary branch `diag/subproc-pool-windows`, never merged
- A workflow that starts on a push to this branch only. `windows-latest`, Python 3.11, 3.12 and 3.13, `fail-fast: false`.
- `diag_subproc_pool.py` repeats the scenario of the exclusive-lock test against unchanged code:
  - 100 times as the test does it;
  - 30 times with the stop at the moment the stage process appears;
  - if both stay clean, with the stop moved from 0 to 3 s in steps of 0.1 s.
- When the folder cannot be removed: print PID, parent PID, start time and command line of every process
  (`Win32_Process`), end the surviving stage process, and try again. The cause is confirmed when the folder can be removed
  right after that and not before.
- Record the result in the ticket, and extend its requirements: a stopped run leaves no process of its stage or agent.

### Step 2: Failing tests
**Files**: `tests/test_process_tree.py`, `tests/test_daemon_subprocess_pool.py`
- A parent that starts a new child every 20 ms is killed while it does so: every recorded PID is gone and the shared working
  directory can be removed at once. Expected to fail on Windows before Step 3.
- SIGTERM exactly between `Popen` and registration, for a stage and for an agent: the child is gone (POSIX). Fails today.
- The child selection as a pure function on made-up process lists: late child, reused parent PID, unrelated process.
- A process that cannot be ended is returned, and the call ends within its time limit.
- `defer_termination`: delivers one signal on exit, restores the handlers, does nothing outside the main thread.
- The exclusive-lock test also asserts that no stage process is alive after `stop_run`.
- `TestCancelKillsWholeTree` and `TestDaemonHousekeeping` get the same cleanup as the first class (`test=self`). All three
  assert that the folder is gone, so a leak names its test instead of appearing at the end of the suite.

### Step 3: Kill the whole tree on Windows
**Files**: `scripts/alongkit/proc.py`
- `_descendants(processes, known)`: the pure selection, with the start time check.
- `_kill_tree_windows(pid, grace)`: the loop from "Design", limited by `grace`. `taskkill` remains the fallback when a system
  call is refused.
- `kill_process_tree` returns the survivors on both systems.

### Step 4: Close the gap on POSIX
**Files**: `scripts/alongkit/proc.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/runner/base.py`
- `proc.defer_termination()`: a context manager around "start and register".
- Use it in `_run_shell_command` and `execute_run`. In `execute_run` a signal delivered right after the start also ends the agent.
- Tried on a copy: 0 of 5 survivors for the stage and for the agent, 0 of 25 with the stop at the moment the stage appears,
  and `tests/test_daemon_subprocess_pool.py` passes.

### Step 5: Prove it and document it
**Files**: `docs/topic--autonomous-environment.md`, the ticket
- The Windows workflow of Step 1 again, now with the fix: 0 folders and 0 surviving processes in every loop.
- The paragraph on process groups says what a stop guarantees on each system.
- Delete the temporary branch.

## Overlap with open tickets
- `feat--daemon-run-and-follow` (plan not approved yet) adds an honest `along daemon stop`. It has to know whether the
  processes are gone, and that answer comes from here. **This ticket should land first.**
  - Shared file: `orchestrator.py`, in different functions. `daemon.py` is changed only there, `proc.py` and
    `runner/base.py` only here.
  - After both: its Step 5 uses the returned PIDs, so that `daemon stop` exits 1 and names them, and `stop_run` does not
    report `cancelled` over a live process.
  - In the other order nothing breaks, but about one Windows leg in 17 stays red for a reason that is not its own.
- `bug--killed-agent-recorded-done` changes `is_pid_alive` in the same file. Not fixed here; the new tests must not depend on it.

## Verification
- `python .along/scripts/test.py tests/test_process_tree.py tests/test_daemon_subprocess_pool.py -q`, then the full suite on Linux.
- Windows, repeated: the loops of Step 1 before and after the fix, on three Python versions.
- Windows, full suite: the `python` CI job (`[ci: python]`) for the final commit. One green run proves little at a rate of
  8 in 133, so the repeated loops are the proof.

## Out of scope
- A child that detaches on purpose and whose parent ended before the stop.
- The gap between start and registration of an ACP agent (`acp/client.py`): read in the code, not tried; a ticket of its own.
- The single `state-lock` leak of 2026-12-20.
