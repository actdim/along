---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: redactor-sk-pattern-mangles-slugs
agent: claude-code
branch: main
commit: e103aded
summary: sk- / sk-ant- key patterns get a left word boundary; slugs and words ending in sk pass unchanged, real keys still redacted; denial targets keep the full issue key.
issues_advanced: []
issues_completed: [bug--redactor-sk-pattern-mangles-slugs]
decisions: []
files: [.along/ISSUES/bug--entity-deletion-gate-quoted-text.md, scripts/alongkit/telemetry/redactor.py, tests/test_anti_silent_fallback.py, tests/test_telemetry_redactor_offloader.py]
---

# Session: Redactor sk pattern mangles slugs

## Summary
sk- / sk-ant- key patterns get a left word boundary; slugs and words ending in sk pass unchanged, real keys still redacted; denial targets keep the full issue key.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: redactor-sk-pattern-mangles-slugs
- 2026-12-23T01:13:44Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T01:13:56Z edit scripts/alongkit/telemetry/redactor.py
- 2026-12-23T01:14:47Z edit .along/ISSUES/bug--entity-deletion-gate-quoted-text.md
- 2026-12-23T01:15:05Z edit tests/test_telemetry_redactor_offloader.py
- 2026-12-23T01:15:16Z edit tests/test_anti_silent_fallback.py
- 2026-12-23T01:16:05Z denied [test_before_stop] : Turn Completion Rejected [gate: test-before-stop]: Source files were modified in this session (scripts/alongkit/telemetry/redactor.py, tests/test_telemetry_r...
