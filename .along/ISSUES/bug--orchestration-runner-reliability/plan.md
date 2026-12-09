# Plan: Orchestration runner reliability

Execution Mode: Role-Based

## Scope & Architecture

Fix the runner, worker and daemon defects listed in the issue on the current one-shot runners, so the
later runtime bridge (`feat--acp-runtime-bridge`) starts from a correct base. No transport change here.

Ordering constraints:
- Step 1 (one run id) comes first: claim release and event correlation in later steps key on it.
- The `effort` part of Step 3 lands after `feat--explicit-runtime-config-and-cli` merges, on top of its
  `resolve_operational_defaults`; if that issue is still open when Step 3 starts, Step 3 skips the
  `effort` item and the issue stays open for it.

Files (owners per step below): `scripts/alongkit/commands/orchestrator.py`, `scripts/alongkit/orchestrator.py`,
`scripts/alongkit/daemon.py`, `scripts/alongkit/runner/base.py`, `scripts/alongkit/runner/opencode.py`,
`scripts/alongkit/proc.py`, `scripts/alongkit/handoff.py`, `scripts/alongkit/session.py`,
`scripts/alongkit/textio.py`, `dashboard/core/watcher.py`, `dashboard/api/runs_api.py`,
`packages/dashboard-ui/src/components/ActiveRunsPanel.tsx`, `packages/dashboard-ui/src/services/apiService.ts`,
`docs/topic--multi-runtime-orchestration.md`, and the tests named per step.

Out of scope: run record retention / GC (separate debt issue if wanted), transport changes, OTel.

## Steps

### Step 1: One run id and persisted transcripts (REQ-2, REQ-7 run id)
- **Owner**: Core Engine.
- **Changes**:
  - `along orchestrate` accepts `--run-id`; `CrossRuntimeOrchestrator` and `PipelineOrchestrator` use it
    instead of minting `orch-*` / `pipe-*` when given; the daemon passes the record's `run-*` id
    (`daemon.py` worker command builder). Standalone CLI runs keep minting ids.
  - `BaseRunner.execute_run`: write stdout and stderr to `<runs dir>/<run_id>.transcript.log` (redacted
    with `telemetry.redactor.Redactor`, capped at 2 MiB keeping head and tail, atomic write), store its
    relative path in the run record via `handoff.finish_run_record(..., transcript=...)`; set `text`
    before the record is written (fixes the ordering bug at `runner/base.py` ~538-550).
  - Timeout path also persists whatever output was captured.
- **Tests (same step)**: `tests/test_orchestrator.py`, `tests/test_pipeline_orchestrator.py`,
  `tests/test_daemon.py` (event `run_id` equals daemon id), `tests/test_handoff_entities.py`
  (transcript field, redaction of a fake token, cap).

### Step 2: Cancel kills the whole tree and finalizes state (REQ-1)
- **Owner**: Process Supervision.
- **Changes**:
  - `BaseRunner.execute_run` wraps the supervised wait in `try/except BaseException`: on `SystemExit`,
    `KeyboardInterrupt` or any exception it calls `proc.kill_process_tree(agent)` before re-raising.
  - When `ALONG_DAEMON_RUN_ID` is set, the runner writes the agent pid and `pid_token` to
    `<daemon runs dir>/<run_id>.agent.json`; `RunnerDaemon.stop_run` kills the worker tree and, if the
    sidecar names a live process with a matching token, the agent tree (covers POSIX, where the agent is
    in its own session and `killpg` on the worker does not reach it).
  - `stop_run` sets `cancel_requested` under `_queue_lock`, then performs kills outside the lock, then
    finalizes under the lock: if the events file has no `run_finished`, the daemon appends
    `run_finished` with status `cancelled`, and calls `handoff.release_claim(slug, run_id)` (works on
    Windows where `taskkill /F` skips the worker's `finally`).
  - Orphan reconciliation after a daemon restart uses the same sidecar.
- **Tests**: `tests/test_daemon_subprocess_pool.py`: a fake agent script that spawns a sleeping grandchild;
  after `stop_run`, no process from the tree survives, `run_finished` (`cancelled`) exists, the slug can be
  re-enqueued at once. POSIX- and Windows-specific cases use `skipif` on `os.name`.

### Step 3: Resume correctness and stage option validation (REQ-3, REQ-4)
- **Owner**: Orchestrator.
- **Changes**:
  - `PipelineOrchestrator` writes its checkpoint after every finished stage (not only on `needs-input`),
    including `attempt_counts`, `retry_counts` and `pending_feedback`, and restores all three on resume.
  - Resume uses only the checkpoint recorded for that run (`checkpoint_file` in the daemon record or
    `<run_id>.checkpoint.json`); the "newest checkpoint in the issue runs dir" fallback is removed.
  - `RunnerDaemon.resume_run`: a `failed` / `interrupted` pipeline run without its checkpoint is refused
    with `RunConflictError` and a message naming the missing file; issue-mode resume stays as is (skips
    passed steps) and gets a regression test.
  - Runners declare `SUPPORTED_STAGE_OPTIONS`; pipeline validation rejects an option the stage runtime
    does not support (for example `base_url` on non-OpenCode) before the run starts; any runner
    construction error inside `run()` emits `run_finished` (`failed`) instead of escaping.
  - Issue-run `effort` override is passed to the worker (after `feat--explicit-runtime-config-and-cli`).
- **Tests**: `tests/test_pipeline_orchestrator.py` (resume after failed stage keeps retry budget; foreign
  checkpoint never loaded; unsupported option rejected), `tests/test_daemon.py` (resume refusal, effort
  passthrough), `tests/test_orchestrator.py` (issue-mode resume regression).

### Step 4: SSE streams and dashboard reconnect (REQ-5)
- **Owner**: Dashboard.
- **Changes**:
  - `dashboard/core/watcher.py`: idle timeout measured from the last emitted event; every `stage_event`
    carries `id: <line index>`; `GET /api/runs/{id}/events` honours `Last-Event-ID` and replays only later
    events; fix the mis-indented heartbeat `yield` in `RepoWatcher` (heartbeat every 15 s only).
  - `ActiveRunsPanel.tsx` / `apiService.ts`: stop closing the `EventSource` on transient errors; reconnect
    with backoff and rely on `Last-Event-ID`; typed handlers only (no `any` / `as`, per
    `packages/dashboard-ui` rules).
- **Tests**: `tests/test_dashboard_runs_api.py` (long active stream not cut, resume from `Last-Event-ID`
  without duplicates, heartbeat spacing with a fake clock); `pnpm --dir packages/dashboard-ui run test`
  for the reconnect logic.

### Step 5: State file locking and daemon housekeeping (REQ-6, REQ-7)
- **Owner**: Core Engine.
- **Changes**:
  - Add `textio.file_lock(path, timeout, stale_after)` generalizing `handoff._claim_lock` (O_EXCL lock
    file, stale detection); `_claim_lock` reuses it. `session.update_state`, `patch_blackboard` and the
    other `state.json` / `blackboard.json` read-modify-write paths take the per-session lock. On lock
    timeout the write fails loudly (error to stderr, non-zero for CLI, gate-visible for hooks), never
    silently drops the update.
  - `RunnerDaemon`: shutdown honours `stop_grace_seconds` (no 5 s cap); stopping workers count toward
    `running_count`; no `kill_process_tree` under `_queue_lock`; run events read incrementally from a
    cached offset and folded summary per run instead of re-parsing `events.jsonl`; the 0.25 s tick reads
    each run record once.
- **Tests**: `tests/test_session_bindings.py` or a new `tests/test_state_locking.py` (two processes
  updating `state.json` concurrently lose no update; stale lock is recovered); `tests/test_daemon.py`
  (concurrency limit with a stopping worker, grace honoured, incremental event folding).

### Step 6: Docs and full gate
- **Owner**: Documentation & QA.
- **Changes**: `docs/topic--multi-runtime-orchestration.md` (run id, transcripts, cancel and resume
  semantics, SSE reconnect); `CHANGELOG.md` entry.

## Verification Plan
- Per-step suites above, then `python .along/scripts/test.py -q`.
- `pnpm --dir packages/dashboard-ui run typecheck` and `run test`.
- `along sanitize`, `along lint`, `python scripts/along_kb_sync.py --check`.
- Manual on Windows: start a pipeline run with a real runtime, stop it from the dashboard, confirm no
  agent process remains (Task Manager / `tasklist`), the card shows cancelled, and the slug re-runs.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 cancel | 2 |
| REQ-2 transcripts | 1 |
| REQ-3 resume | 3 |
| REQ-4 effort, stage options | 3 |
| REQ-5 SSE | 4 |
| REQ-6 state locking | 5 |
| REQ-7 daemon housekeeping, one run id | 1, 5 |

## Risks & Rollback
- Kill tests are timing-sensitive on Windows CI: use generous waits and process-existence polling, not sleeps.
- State locking adds contention between hooks and the daemon: lock scope is the read-modify-write only;
  timeout default 5 s; failures are reported, not swallowed.
- Removing the checkpoint fallback can refuse resumes that "worked" by loading another run's checkpoint;
  this is intended and noted in the changelog.
- Rollback: revert per step; no data migration (new record fields are optional for readers).
