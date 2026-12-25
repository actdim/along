# Plan: hook writes tool-call facts to the ledger instead of a tracer it cannot reach

Issue: `bug--hook-otel-export-noop`
Execution Mode: Role-Based (along-team, single-agent sequential): 6 files across the hook entry point, the session ledger (core), telemetry conventions, tests and docs.

## 1. Current state (checked 2026-12-25)
- `scripts/along_hook.py` (after `evaluate_event`, when `ALONG_RUN_ID` is set and the decision is not deny) looks up `Tracer.get_active()` and adds `hook.pre_tool.*` / `hook.post_tool.*` span events. The hook is a child process of the runtime, `_ACTIVE_TRACER` is only set in the orchestrator process, so the block never runs.
- The ledger (`session.append_event`) already has kind `tool` in `EVENT_KINDS`, but nothing writes it. PostToolUse writes `edit` records only for file writes; PreToolUse writes only `deny`.
- `EVENT_EXTRA_FIELDS` has `tool`, but no runtime, phase, decision, exit code or duration; `conventions.ledger_event_attributes` maps only the base fields.
- `_compact_events` keeps `EVENTS_MAX = 2000` records by dropping the oldest `edit` records first.

## 2. Change
1. `scripts/alongkit/session.py`:
   - `EVENT_EXTRA_FIELDS` gains `phase`, `runtime`, `decision`, `exit_code`, `duration_ms`, `run_id` (REQ-2).
   - `_compact_events` drops the oldest `tool` records before `edit` records, so per-call records never push out attribution data.
2. `scripts/along_hook.py`: the tracer block is removed (REQ-1). In its place, when `ALONG_RUN_ID` is set, the decision is not deny and the event is PreToolUse or PostToolUse with a tool name, one `tool` record goes to the bound session's ledger (`session.record_event`, no record for an unbound session): `tool`, `phase` (`pre`/`post`), `runtime`, `decision`, `run_id`, and on PostToolUse `exit_code` and `duration_ms` when the payload's `toolResult` carries `exitCode` / `durationMs` (REQ-2). Fail-open as before: a ledger fault never blocks the hook. Interactive sessions (no `ALONG_RUN_ID`) write nothing new.
3. `scripts/alongkit/telemetry/conventions.py`: `ledger_event_attributes` also maps the new fields (`tool.name`, `along.hook.phase`, `along.hook.runtime`, `along.hook.decision`, `process.exit.code`, `tool.duration_ms`, `along.run.id`), so the ledger exporter of `feat--run-telemetry-projection` projects the same attributes the dead block meant to emit.

## 3. Verification
- New `tests/test_hook_ledger_tool_events.py`: run `scripts/along_hook.py` as a separate process in a temp repo with a bound in-progress issue:
  - with `ALONG_RUN_ID` set, a PreToolUse and a PostToolUse (payload with `toolResult.exitCode` / `durationMs`) leave `tool` records in `events.jsonl` with tool, phase, runtime, decision, run_id, exit_code, duration_ms (REQ-3);
  - without `ALONG_RUN_ID`, no `tool` record is written;
  - static check: `scripts/along_hook.py` no longer references `Tracer.get_active` (REQ-1).
- Unit: `ledger_event_attributes` maps the new fields; `_compact_events` drops `tool` records first.
- Full suite `python .along/scripts/test.py -q`.

## 4. Docs
- `docs/topic--session-lifecycle.md` (`events.jsonl` row): tool-call records in orchestrated runs.
- `docs/topic--agent-run-protocol.md`: hooks feed telemetry through the ledger `tool` records, not a tracer.

## 5. Close
- Commit via `along commit` on `main`, `along wrap hook-otel-export-noop --no-decisions`, push after your yes.

## Revision 2 (2026-12-25T18:27:55Z, along plan revise)

Reason: preflight-answered reads get no record; compaction test filler kind adjusted

Found during the work:
- Read-only calls answered by the hook preflight (for example `view_file`) never reach `evaluate_event`, so they get no `tool` record; the removed tracer block had the same scope. Documented in `docs/topic--agent-run-protocol.md`.
- `tests/test_autonomous_gate_profile.py::test_stop_survives_ledger_compaction` padded the ledger with `kind: tool` records as generic filler and relied on head truncation dropping an old `approve`. With `tool` records now dropped first (this plan, 2.1), the filler kind is changed to `test` so the test still exercises its own scenario; its assertions are unchanged.
