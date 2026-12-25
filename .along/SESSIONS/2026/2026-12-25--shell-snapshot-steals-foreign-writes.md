---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: shell-snapshot-steals-foreign-writes
agent: claude-code
branch: main
commit: 3b030b5a
summary: "Stop plan gate no longer charges a session for another session's write made during its shell command: shell tree-diff paths go to turn_shell_writes, are excused when another session wrote them explicitly or they belong to another live issue, and never excuse anything for other sessions. 6 overlap regression tests; full suite green."
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [bug--shell-snapshot-steals-foreign-writes]
decisions: []
files: [.along/ISSUES/bug--shell-snapshot-steals-foreign-writes.md, docs/topic--runtime-hooks-and-gates.md, scripts/alongkit/hooks/predicates.py, tests/test_gates_traceability.py]
---

# Session: Shell snapshot steals foreign writes

## Summary
Stop plan gate no longer charges a session for another session's write made during its shell command: shell tree-diff paths go to turn_shell_writes, are excused when another session wrote them explicitly or they belong to another live issue, and never excuse anything for other sessions. 6 overlap regression tests; full suite green.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: shell-snapshot-steals-foreign-writes
- 2026-12-25T18:36:22Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T18:36:49Z edit tests/test_gates_traceability.py
- 2026-12-25T18:37:28Z edit scripts/alongkit/hooks/predicates.py (x3)
- 2026-12-25T18:38:55Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-25T18:46:57Z test pass (Pre-Commit Quality Gate)
- 2026-12-25T18:47:30Z edit .along/ISSUES/bug--shell-snapshot-steals-foreign-writes.md
