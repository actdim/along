---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: hook-otel-export-noop
agent: claude-code
branch: main
commit: 18545ccc
summary: 'The hook no longer looks for a tracer it cannot reach: in orchestrated runs it writes one tool record per allowed Pre/PostToolUse (tool, phase, runtime, decision, run id, exit code, duration) to the session ledger, conventions map those fields for the ledger exporter, and compaction drops tool records before edits.'
milestone: v5.1.0-language-ecosystem-expansion
issues_advanced: []
issues_completed: [bug--hook-otel-export-noop]
decisions: []
files: [docs/topic--agent-run-protocol.md, docs/topic--session-lifecycle.md, scripts/along_hook.py, scripts/alongkit/session.py, scripts/alongkit/telemetry/conventions.py, tests/test_autonomous_gate_profile.py, tests/test_hook_ledger_tool_events.py]
---

# Session: Hook otel export noop

## Summary
The hook no longer looks for a tracer it cannot reach: in orchestrated runs it writes one tool record per allowed Pre/PostToolUse (tool, phase, runtime, decision, run id, exit code, duration) to the session ledger, conventions map those fields for the ledger exporter, and compaction drops tool records before edits.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: hook-otel-export-noop
- 2026-12-25T18:16:22Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T18:16:33Z step 1: pending -> in-progress
- 2026-12-25T18:16:58Z edit scripts/alongkit/session.py (x2)
- 2026-12-25T18:17:04Z edit scripts/alongkit/telemetry/conventions.py (x2)
- 2026-12-25T18:17:59Z edit scripts/along_hook.py (x2)
- 2026-12-25T18:18:29Z edit tests/test_hook_ledger_tool_events.py
- 2026-12-25T18:21:52Z step 1: in-progress -> passed
- 2026-12-25T18:21:54Z step 2: pending -> in-progress
- 2026-12-25T18:22:24Z step 2: in-progress -> passed
- 2026-12-25T18:22:26Z step 3: pending -> in-progress
- 2026-12-25T18:22:36Z edit docs/topic--agent-run-protocol.md
- 2026-12-25T18:22:48Z edit docs/topic--session-lifecycle.md
- 2026-12-25T18:27:33Z edit tests/test_autonomous_gate_profile.py (x2)
- 2026-12-25T18:27:55Z plan recorded: revision 2 (along plan revise): preflight-answered reads get no record; compaction test filler kind adjusted
- 2026-12-25T18:32:12Z step 3: in-progress -> passed

### Review step-1

#### Step 1 review: ledger fields, compaction, conventions

VERDICT: PASS

- `session.EVENT_EXTRA_FIELDS` adds `phase`, `runtime`, `decision`, `exit_code`, `duration_ms`, `run_id`; `tool` kind already existed in `EVENT_KINDS`.
- `_compact_events` drops the oldest `tool` records first, then `edit` records; the existing edit-first test still passes (no `tool` records there).
- `conventions.ledger_event_attributes` maps the new fields (`tool.name`, `along.hook.phase|runtime|decision`, `process.exit.code`, `tool.duration_ms`, `along.run.id`).
- Tests: compaction order and attribute mapping in `tests/test_hook_ledger_tool_events.py`; `tests/test_parallel_closeout.py` green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS)
- Diff Scope Audit: EXECUTED (PASS) [session.py, telemetry/conventions.py, test file]
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [static search: kind readers filter by kind; unknown extra fields were dropped before and are now kept only for these six names]
- Documentation Parity: SKIPPED (step 3)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 review: hook writes tool records instead of looking for a tracer

VERDICT: PASS

- `scripts/along_hook.py`: the `Tracer.get_active()` block is gone; `_record_tool_call` writes one `tool` record per allowed Pre/PostToolUse when `ALONG_RUN_ID` is set (tool, phase, runtime, decision, run_id; exit_code and duration_ms from `toolResult` on PostToolUse), via `session.record_event` with `event_session_key(event)`. Fail-open.
- Found while testing: read-only calls answered by the hook preflight (`view_file`) never reach `evaluate_event`, so they get no record; the dead block had the same scope. Documented in step 3.
- Tests (separate process): orchestrated run records pre and post with every field; no `ALONG_RUN_ID` writes none; the hook source has no tracer lookup. Hook suites (`test_hooks_core`, `test_hooks_generic`) green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS)
- Diff Scope Audit: EXECUTED (PASS) [along_hook.py, test file]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: DEGRADED (PASS) [static search: only orchestrated runs (ALONG_RUN_ID from runner/base.py) write the new record]
- Documentation Parity: SKIPPED (step 3)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 review: docs and full verification

VERDICT: PASS

- `docs/topic--agent-run-protocol.md` (hook channel): the hook writes `tool` ledger records in orchestrated runs; the exporter projects them; preflight-answered reads get none.
- `docs/topic--session-lifecycle.md` (`events.jsonl` row): tool records, dropped first on compaction.
- `tests/test_autonomous_gate_profile.py`: compaction test filler changed from `tool` to `test` records (assertions unchanged), recorded in plan revision 2.
- Full suite: 3102 passed, 24 skipped, 1260 subtests passed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [full suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: DEGRADED (PASS) [static search; full suite green]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)
