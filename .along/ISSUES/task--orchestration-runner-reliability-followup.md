---
protocol: along
protocol_version: "4.9.1"
slug: orchestration-runner-reliability-followup
type: task
status: in-progress
priority: medium
created: 2026-12-11
updated: 2026-12-11
agent: antigravity
tags: [orchestrator, daemon, hooks, windows]
blocked_by: []
related: [bug--orchestration-runner-reliability, feat--explicit-runtime-config-and-cli]
plan_status: needs-approval
---

# Follow-up on orchestration-runner-reliability: hook state_lock TimeoutError and Windows manual cancel check

## Problem

`bug--orchestration-runner-reliability` was implemented (commit `d5a34a69`) and wrapped (commit `9aa86096`) with 2245 Python tests passing, `pnpm --dir packages/dashboard-ui run typecheck` passing, and `along sanitize`, `along lint`, and `python scripts/along_kb_sync.py --check` clean. Some follow-up items remain from that work.

### What Was Completed in bug--orchestration-runner-reliability
- Step 1: `--run-id` end-to-end (`along orchestrate` / `daemon._build_worker_command`), redacted 2 MiB-capped transcripts (`handoff.write_transcript`, `BaseRunner.execute_run`), `text` written before record flush.
- Step 2: `proc.kill_process_tree` on `BaseException`, `<run_id>.agent.json` sidecar, `RunnerDaemon.stop_run` kills outside `_queue_lock` + `finalize_cancelled_run` (`run_finished` `cancelled` + `release_claim`), orphan reconciliation.
- Step 3: checkpoint written after every finished stage and on failure, `attempt_counts`/`retry_counts`/`pending_feedback` restored, no foreign checkpoint fallback, `RunConflictError` when checkpoint missing, `SUPPORTED_STAGE_OPTIONS` validation (`OpenCodeRunner`: `base_url`), `--effort` passthrough for issue runs.
- Step 4: SSE idle timeout from last event, `id:` + `Last-Event-ID`, 15 s `RepoWatcher` heartbeat, UI backoff reconnect (`packages/dashboard-ui/src/services/sseReconnect.ts`).
- Step 5: `textio.file_lock` + `session.state_lock` (applied in `session.py`, `handoff.py`, `orchestrator.py`), `stop_grace_seconds` honoured, stopping workers counted in `concurrency`, incremental `_fold_events`.
- Step 6: `docs/topic--multi-runtime-orchestration.md` updated.

## Remaining / Unfinished Items

1. **Hook `state_lock` `TimeoutError` handling (`scripts/alongkit/hooks/predicates.py:1711`)**:
   `session.update_state(repo_root, bl_slug, phase="planning", plan_approved=False)` is called when revoking a forged approval. Because `session.update_state` now acquires `session.state_lock` (10 s timeout) and raises `TimeoutError` on contention, an unhandled `TimeoutError` here crashes the hook instead of returning a gate-visible denial/error message.
   - Severity (re-checked 2026-12-11): not fail-open. The `TimeoutError` (a subclass of `OSError`) propagates out of `evaluate_event` and is caught in `scripts/along_hook.py` (~line 443), which returns DENY with exit code 2 ("Along Runtime Gate Error: ..."); the top-level fail-open handler is not reached. On the Stop event the agent is blocked from stopping with a generic message. The residual gap: the forged approval stays in `state.json` and the binding until a later Stop evaluation succeeds, so source edits keep passing the plan gate meanwhile, and the message does not say what happened. This only occurs under state-lock contention (another writer holding the lock for 10 s).
2. **Manual live verification on Windows** (deferred from `bug--orchestration-runner-reliability/plan.md`):
   Start a pipeline run with a real runtime, stop it from the dashboard UI, confirm in Task Manager / `tasklist` that no agent process remains, the card shows `cancelled`, and the slug can be re-enqueued and re-run.
3. **Coordination check with `feat--explicit-runtime-config-and-cli`**:
   `daemon._build_worker_command` already passes `--effort` for `issue` runs ahead of `feat--explicit-runtime-config-and-cli` (`in-progress`). Once that feature lands `resolve_operational_defaults`, verify there is no conflict or dropped override.
4. **Dashboard UI Vitest re-run on final tree**:
   `pnpm --dir packages/dashboard-ui run test` (6 files, 28 tests) passed in Step 4 and no UI files were edited afterwards, but it was not re-run at final wrap time (only `typecheck` was).
5. **Order-dependent test failure** (seen 2026-12-11 on the full run, `python .along/scripts/test.py -q`: 1 failed, 2251 passed):
   `tests/test_runtime_adapters.py::TestDeepSeekTimeoutAndTelemetryIntegration::test_wrap_and_doctor_surface_usage_telemetry_and_noop_when_absent` fails in the full suite and passes alone. Find the leaking state (a lock file, env or temp dir shared with another test) and make it hermetic.

## Requirements
- REQ-1: `scripts/alongkit/hooks/predicates.py` MUST catch `TimeoutError` around `session.update_state` (and any other `state_lock`-protected writes in hooks) and return a clear gate-visible message; on the forged-approval path it MUST still revoke what it can without the lock (the session binding), record the deny event, and keep the Stop blocked with a message naming the locked state file.
- REQ-2: Re-run `pnpm --dir packages/dashboard-ui run test` on the current tree and complete the manual Windows dashboard cancel verification with a real runtime.
- REQ-3: Verify `--effort` passthrough in `daemon._build_worker_command` remains intact after `feat--explicit-runtime-config-and-cli` merges.
- REQ-4: The full suite MUST pass deterministically; the order-dependent failure in `tests/test_runtime_adapters.py` (item 5) MUST be made hermetic.

## Acceptance Criteria
- [x] Hermetic test: `hooks/predicates.py` handles `TimeoutError` from `session.update_state` cleanly and returns a gate-visible message; under a held state lock the forged-approval Stop path revokes the binding approval, records the deny event and blocks the Stop with a message naming the locked file.
- [ ] The DeepSeek telemetry test passes in the full suite run, not only alone. (2026-12-11: not reproduced in 10 consecutive full runs, all 2253 passed; the one failure was seen once with no traceback kept. A concurrent run with Vitest exhausted memory and crashed pytest-xdist workers, so memory pressure is a plausible cause. Kept open: capture the traceback if it recurs.)
- [ ] Manual Windows check completed: real runtime pipeline stopped from dashboard leaves zero agent processes, shows `cancelled`, and re-runs cleanly.
- [x] `pnpm --dir packages/dashboard-ui run test`, `pnpm --dir packages/dashboard-ui run typecheck`, and `python .along/scripts/test.py -q` pass.
