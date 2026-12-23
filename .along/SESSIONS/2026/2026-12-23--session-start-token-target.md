---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: session-start-token-target
agent: claude-code
branch: main
commit: 3c475016
summary: Session-start reads are checked in tokens (mandatory_session_tokens, 4,500) instead of bytes; CONSTRAINTS.md lists one ADR key per active ADR. Mandatory reads went from ~8,180 to ~4,090 tokens. The 3k goal was dropped because AGENTS.md + ISSUES.md alone are ~3k.
milestone: v5.1.0-language-ecosystem-expansion
issues_advanced: []
issues_completed: [debt--session-start-token-target]
decisions: [ADR-2026-12-23--session-start-token-target-4500]
files: [.along/ISSUES/debt--session-start-token-target.md, .along/ISSUES/debt--session-start-token-target/plan.md, docs/topic--cli-reference.md, scripts/alongkit/entities/decisions.py, skills/along-init/protocol-reference.md, tests/test_alongkit.py, tests/test_context_budget.py, tests/test_modular_decisions.py]
---

# Session: Session start token target

## Summary
Session-start reads are checked in tokens (mandatory_session_tokens, 4,500) instead of bytes; CONSTRAINTS.md lists one ADR key per active ADR. Mandatory reads went from ~8,180 to ~4,090 tokens. The 3k goal was dropped because AGENTS.md + ISSUES.md alone are ~3k.

## Decisions
- [ADR-2026-12-23--session-start-token-target-4500]

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: session-start-token-target
- 2026-12-23T15:23:58Z edit .along/ISSUES/debt--session-start-token-target/plan.md
- 2026-12-23T15:26:28Z plan approved (along plan approve) approved_via: cli, plan_sha256: 6327be548224
- 2026-12-23T15:26:48Z edit scripts/alongkit/entities/decisions.py (x2)
- 2026-12-23T15:28:01Z edit tests/test_context_budget.py (x3)
- 2026-12-23T15:28:14Z edit tests/test_modular_decisions.py (x2)
- 2026-12-23T15:28:17Z edit tests/test_alongkit.py
- 2026-12-23T15:29:29Z edit docs/topic--cli-reference.md
- 2026-12-23T15:29:36Z edit skills/along-init/protocol-reference.md
- 2026-12-23T15:34:57Z edit tests/test_context_budget.py
- 2026-12-23T15:39:54Z edit .along/ISSUES/debt--session-start-token-target.md
- 2026-12-23T15:44:32Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-23T15:48:56Z test pass (Pre-Commit Quality Gate)
