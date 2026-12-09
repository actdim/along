---
protocol: along
slug: run-telemetry-dual-source
type: decision
title: "Run telemetry combines the hook ledger and the runtime event stream"
date: 2026-12-09
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-09--run-telemetry-dual-source - Run telemetry combines the hook ledger and the runtime event stream

- Date: 2026-12-09
- Status: accepted
- Context: ADR-2026-10-05--session-event-ledger-feeds-telemetry makes the hook-written session ledger the source of truth and telemetry a fail-open projection of it. In code, Tracer.tool_span, Tracer.llm_span and conventions.ledger_event_attributes exist but are never called; only orchestrator phase spans and proc.py command results reach OTLP. Hooks fire in every launch mode but do not see turns, messages, plans, model usage or transcripts; a runtime event stream (ACP session/update) sees those but only for runs the orchestrator launched.
- Decision: Extends ADR-2026-10-05. (1) The hook ledger stays the source of facts: tool calls, file paths, gate decisions, tests, approvals. (2) The runtime event stream of orchestrated runs adds run, turn and LLM spans, token usage and the persisted transcript. (3) The orchestrator assigns the session key before launch, so ledger events and stream events of one run share run id and session key and land in one trace. (4) One exporter builds the OTel tree from both sources: tool spans come from the ledger (no double counting) and are enriched with duration and status from the stream when available; LLM spans come only from the stream. Interactive sessions without a runner are exported from the ledger alone.
- Consequences: Interactive sessions keep full fact telemetry; orchestrated runs get model and turn detail on top. Correlation depends on the orchestrator binding the session key up front, which ties this to the runtime bridge and session-binding work. The exporter has to merge two streams with different timing guarantees; the ledger keeps its non-fail-open attribution role and telemetry stays fail-open.
