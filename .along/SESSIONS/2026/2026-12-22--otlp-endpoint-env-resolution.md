---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-22
slug: otlp-endpoint-env-resolution
agent: claude-code
branch: main
commit: cea2e3c9
summary: Telemetry reads OTEL settings from os.environ, .along/.env, ~/.along/.env; OTEL_EXPORTER_OTLP_ENDPOINT is a spec base URL (+/v1/traces); telemetry status shares the resolver, sends auth headers, reports 401/403 as auth failure. Verified against local OpenObserve.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [bug--otlp-endpoint-env-resolution]
decisions: []
files: [docs/topic--agent-run-protocol.md, docs/topic--multi-runtime-orchestration.md, scripts/alongkit/commands/telemetry.py, scripts/alongkit/telemetry/otlp.py, tests/test_along_exec.py, tests/test_telemetry_otlp.py]
---

# Session: Otlp endpoint env resolution

## Summary
Telemetry reads OTEL settings from os.environ, .along/.env, ~/.along/.env; OTEL_EXPORTER_OTLP_ENDPOINT is a spec base URL (+/v1/traces); telemetry status shares the resolver, sends auth headers, reports 401/403 as auth failure. Verified against local OpenObserve.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: otlp-endpoint-env-resolution
- 2026-12-22T11:07:00Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-22T11:07:25Z edit scripts/alongkit/telemetry/otlp.py (x2)
- 2026-12-22T11:08:05Z edit scripts/alongkit/commands/telemetry.py (x6)
- 2026-12-22T11:08:50Z edit tests/test_along_exec.py
- 2026-12-22T11:10:48Z edit tests/test_telemetry_otlp.py (x4)
- 2026-12-22T11:11:17Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-22T11:11:30Z edit docs/topic--agent-run-protocol.md (x2)
