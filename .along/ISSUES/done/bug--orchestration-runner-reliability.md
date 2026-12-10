---
protocol: along
protocol_version: "4.9.1"
slug: orchestration-runner-reliability
type: bug
status: done
completed: 2026-12-10
priority: high
created: 2026-12-09
updated: 2026-12-10
agent: claude-code
tags: [orchestrator, daemon, runner, reliability, windows]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: [feat--acp-runtime-bridge, feat--explicit-runtime-config-and-cli, feat--agent-execution-gate-telegram, feat--unified-daemon-dashboard-service]
plan_status: approved
---

# Orchestration runner reliability: cancel, transcripts, resume, SSE, state locking

## Problem

An audit of the daemon, worker and runner chain (2026-12-09; daemon -> `along_exec.py orchestrate` worker ->
`BaseRunner.execute_run` -> `subprocess.Popen` + `communicate()`) found defects that are independent of the
future runtime bridge (`feat--acp-runtime-bridge`) and should be fixed on the current runners first.
Line numbers are as of commit `0efb4e6`.

1. Cancel orphans the agent on POSIX. Worker and agent are both spawned with `start_new_session`
   (`proc.spawn_group_kwargs`), so `killpg` on the worker group does not reach the agent. The worker
   SIGTERM handler exits (`orchestrator.py` ~970), the pipeline handler kills only shell stages, and
   `BaseRunner` does not kill its child on `SystemExit` (`runner/base.py` ~488-505). The agent keeps
   editing files after the run is reported cancelled.
2. Cancel on Windows leaves state behind. `taskkill /T /F` skips `finally` blocks: no `run_finished`
   event, and the issue claim in `state.json` stays until its TTL (role timeout + 300 s), so re-enqueueing
   the slug is rejected meanwhile (`daemon.py` ~1181).
3. Agent output is lost. `communicate()` buffers everything until exit (no progress during a stage), and
   `record["text"]` is set after `handoff.finish_run_record` already wrote the record
   (`runner/base.py` ~538-550), so transcripts are never persisted.
4. Pipeline resume of `failed` / `interrupted` runs is broken. A checkpoint is written only on
   `needs-input`, but `RunnerDaemon.resume_run` accepts `failed` and `interrupted`, and `--resume` without a
   checkpoint raises `FileNotFoundError` (`orchestrator.py` ~1096). Without an explicit file the resume
   path picks the newest `*.checkpoint.json` in the issue runs dir, which may belong to another run.
   `attempt_counts`, `retry_counts` and `pending_feedback` are saved but not restored, so the retry budget
   resets on every resume.
5. Issue-run `effort` override is dropped: the issue worker command passes runtime and model but not
   effort (`daemon.py` ~1256-1268).
6. A stage `base_url` is passed to every runner class (`orchestrator.py` ~1509); non-OpenCode runners do
   not accept it, and the resulting `TypeError` is not turned into a `run_finished` event.
7. SSE streams: `/api/runs/{id}/events` cuts streams after `max_idle_seconds` measured from stream start,
   not from the last event (`dashboard/core/watcher.py` ~146); there is no `id:` / `Last-Event-ID`
   replay; `RepoWatcher` yields a heartbeat on every idle tick because of a mis-indented `yield`
   (`watcher.py` ~86-88); the UI closes on error without reconnecting.
8. `state.json` read-modify-write in `session.update_state` / `patch_blackboard` runs without a lock while
   hooks and agent CLIs write the same file; only claims are locked.
9. Daemon housekeeping: shutdown caps the grace at 5 s despite `stop_grace_seconds` (`daemon.py` ~1743);
   a cancelled worker that has not exited is not counted in `running_count`, so concurrency can be
   exceeded; `kill_process_tree` runs while holding `_queue_lock`; every 0.25 s tick re-reads all run JSON
   files and re-parses the whole `events.jsonl` on each new event; run records have no retention.
10. One run has two unrelated ids: events use `orch-*` / `pipe-*`, the daemon uses `run-*`.

## Requirements
- REQ-1: Cancelling a run MUST terminate the agent process tree on POSIX and Windows, write a
  `run_finished` event with status `cancelled`, and release the run's claim before the cancel call returns.
- REQ-2: `BaseRunner` MUST persist the agent stdout/stderr transcript of every run (bounded, redacted via
  `telemetry.redactor`) next to the run record, and the record MUST reference it.
- REQ-3: Resume MUST either restore a run from its own checkpoint (including attempt, retry and pending
  feedback state) or refuse with an actionable error; it MUST never load another run's checkpoint.
- REQ-4: Issue-run overrides MUST pass `effort` to the worker, and stage options unsupported by a runtime
  (such as `base_url`) MUST fail validation with a clear message and a `run_finished` event.
- REQ-5: Run SSE streams MUST time out on inactivity rather than total age, emit event ids and honour
  `Last-Event-ID`, and the UI MUST reconnect; the repo watcher MUST send heartbeats only every 15 s.
- REQ-6: Blackboard `state.json` writes MUST be serialized with a file lock shared by hooks, CLI and daemon.
- REQ-7: The daemon MUST honour `stop_grace_seconds`, count stopping workers toward concurrency, not hold
  `_queue_lock` during process kills, and read run events incrementally; one run MUST have one run id.

## Acceptance Criteria
- [x] POSIX and Windows tests: cancel kills a long-running fake agent and its children, emits `run_finished` (`cancelled`), and the slug can be re-enqueued immediately.
- [x] Run records reference a persisted, redacted transcript file for done, failed and timed-out runs.
- [x] Resume tests: failed and interrupted pipeline runs resume from their own checkpoint with retry counters intact; a run without a checkpoint is refused with an actionable message.
- [x] Issue runs carry `effort`; an unsupported stage option fails validation with a `run_finished` event.
- [x] SSE: a 45-minute active stream is not cut; reconnect with `Last-Event-ID` resumes without duplicates; idle repo watcher heartbeats are 15 s apart.
- [x] Concurrent `state.json` writers (hook + daemon) lose no update in a stress test.
- [x] Event `run_id` equals the daemon run id.
- [x] Automated tests passing (`python .along/scripts/test.py -q`).

## Coordination
- `feat--explicit-runtime-config-and-cli` (in progress) rewires runtime/model/effort resolution in
  `orchestrator.py`, `daemon.py` and `runs_api.py`. Land REQ-4 after it, on top of
  `resolve_operational_defaults`, to avoid conflicting edits.
- REQ-2 and REQ-7 (run id) are prerequisites for `feat--acp-runtime-bridge` and
  `feat--run-telemetry-projection`.
