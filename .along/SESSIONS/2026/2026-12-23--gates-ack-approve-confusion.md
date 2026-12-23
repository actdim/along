---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: gates-ack-approve-confusion
agent: claude-code
branch: main
commit: ef9229bf
summary: ack settles on a user reply after the denial; approve needs one; both named in help and gate messages; ADR records the settlement rule.
issues_advanced: []
issues_completed: [bug--gates-ack-approve-confusion]
decisions: [ADR-2026-12-23--denial-ack-and-approve-settlement]
files: [docs/topic--cli-reference.md, docs/topic--runtime-hooks-and-gates.md, scripts/alongkit/commands/gates.py, scripts/alongkit/hooks/default_gates.yaml, scripts/alongkit/hooks/predicates.py, scripts/alongkit/lifecycle.py, scripts/alongkit/session.py, skills/along-init/protocol-reference.md, skills/along-init/protocol.md, tests/test_anti_silent_fallback.py, tests/test_wrap_atomicity.py]
---

# Session: Gates ack approve confusion

## Summary
ack settles on a user reply after the denial; approve needs one; both named in help and gate messages; ADR records the settlement rule.

## Decisions
- [ADR-2026-12-23--denial-ack-and-approve-settlement]

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: gates-ack-approve-confusion
- 2026-12-23T01:47:48Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T01:48:12Z edit scripts/alongkit/session.py (x3)
- 2026-12-23T01:48:44Z edit scripts/alongkit/commands/gates.py (x3)
- 2026-12-23T01:48:59Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-23T01:49:02Z edit scripts/alongkit/hooks/default_gates.yaml
- 2026-12-23T01:49:12Z edit scripts/alongkit/lifecycle.py
- 2026-12-23T01:49:31Z edit skills/along-init/protocol.md
- 2026-12-23T01:49:34Z edit skills/along-init/protocol-reference.md
- 2026-12-23T01:49:37Z edit docs/topic--cli-reference.md
- 2026-12-23T01:49:40Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-23T01:50:28Z edit tests/test_anti_silent_fallback.py (x3)
- 2026-12-23T01:55:48Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-23T01:56:12Z edit skills/along-init/protocol.md
- 2026-12-23T01:56:29Z edit tests/test_wrap_atomicity.py
- 2026-12-23T02:00:56Z test pass (Pre-Commit Quality Gate)
