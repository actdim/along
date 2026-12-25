---
protocol: along
protocol_version: "4.9.1"
slug: run-telemetry-projection
type: feat
status: open
priority: medium
created: 2026-12-09
updated: 2026-12-25
agent: claude-code
tags: [telemetry, otel, ledger, observability]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: [debt--schema-driven-data-structures, docs--telemetry-schema]
related: [feat--acp-runtime-bridge, feat--agent-run-protocol-and-observability, debt--schema-driven-data-structures, docs--telemetry-schema, bug--hook-otel-export-noop]
parent: feat--agent-run-protocol-and-observability
---

# Run telemetry projection: ledger tool spans plus runtime-stream LLM and turn spans

## Problem

The telemetry core is built (`scripts/alongkit/telemetry/`: tracer, OTLP/HTTP exporter, WAL spool,
redactor, offloader), but only orchestrator phase spans and `proc.py` command results reach OTLP.
`Tracer.tool_span`, `Tracer.llm_span` and `conventions.ledger_event_attributes` exist and are never called,
and the hook-written session ledger is not projected into spans, although the epic and
`ADR-2026-10-05--session-event-ledger-feeds-telemetry` assign that projection here.
`ADR-2026-12-09--run-telemetry-dual-source` decides how ledger and runtime stream combine.

## Requirements
- REQ-1: An exporter MUST project ledger records (`events.jsonl`) into OTel tool span events or spans using
  `ledger_event_attributes`, for interactive sessions (no runner) and for orchestrated runs, fail-open.
- REQ-2: For orchestrated runs, the exporter MUST add run, turn and LLM spans (model, token usage) from the
  run event stream of `feat--acp-runtime-bridge`, under the same trace as the ledger spans of that run.
- REQ-3: Tool spans MUST come from the ledger only and be enriched with duration and status from the
  stream when both describe the same call, so no call is counted twice.
- REQ-4: Correlation MUST use the run id and session key the orchestrator sets before launch; records
  without a run id belong to a session-level trace.
- REQ-5: Export MUST be incremental (byte offset per source) and resumable after a restart, without
  re-exporting already sent records.

## Acceptance Criteria
- [ ] An interactive session with edits and tests produces a trace with tool spans in OpenObserve (or a test OTLP sink).
- [ ] An orchestrated run produces one trace with run, turn, LLM and tool spans, with no duplicated tool spans.
- [ ] Exporter restart does not duplicate spans; collector outage spools and replays.
- [ ] Automated tests passing (`python .along/scripts/test.py -q`).

## Sequencing
REQ-1, REQ-4 (session-level part) and REQ-5 do not depend on the bridge and can start right after
`bug--orchestration-runner-reliability` unifies the run id; REQ-2 and REQ-3 need `feat--acp-runtime-bridge`.
