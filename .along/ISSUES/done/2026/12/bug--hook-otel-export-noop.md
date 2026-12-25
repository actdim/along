---
protocol: along
protocol_version: "4.9.1"
slug: hook-otel-export-noop
type: bug
status: done
completed: 2026-12-25
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [telemetry, otel, hooks]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: [feat--run-telemetry-projection, docs--telemetry-schema]
parent: feat--agent-run-protocol-and-observability
plan_status: approved
---

# Hook OTel export never fires: the hook looks for a tracer that lives only in the orchestrator process

## Problem

`scripts/along_hook.py` (block after `evaluate_event`, guarded by `ALONG_RUN_ID`) adds
`hook.pre_tool.*` / `hook.post_tool.*` span events with `ledger_event_attributes` to
`Tracer.get_active().active_span`. `Tracer.get_active()` returns a process-global
(`scripts/alongkit/telemetry/tracer.py`, `_ACTIVE_TRACER`) set inside the orchestrator process.
The hook runs as a separate child process of the runtime, so the lookup is always `None`
and the block silently does nothing, also in orchestrated runs. Nothing reports it.

Direction (per `ADR-2026-10-05--session-event-ledger-feeds-telemetry` and
`ADR-2026-12-09--run-telemetry-dual-source`): the hook writes facts only to the session ledger;
OTel export is done by the ledger exporter of `feat--run-telemetry-projection`, not from the hook.

## Requirements
- REQ-1: The hook MUST NOT carry an OTel export path that cannot reach a tracer; the dead block MUST be removed or replaced by a ledger write.
- REQ-2: Every attribute the dead block meant to emit (tool name, runtime, decision, exit code, duration) MUST be present in the ledger record so the exporter can project it.
- REQ-3: A test MUST prove that an orchestrated-run hook call (`ALONG_RUN_ID` set, separate process) leaves those fields in `events.jsonl`.

## Acceptance Criteria
- [x] No hook code path depends on `Tracer.get_active()`.
- [x] Ledger records of PreToolUse/PostToolUse carry runtime, decision, exit code and duration when the runtime supplies them.
- [x] Automated tests passing (`python .along/scripts/test.py -q`).
