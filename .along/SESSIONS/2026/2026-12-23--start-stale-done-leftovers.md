---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: start-stale-done-leftovers
agent: claude-code
branch: main
commit: 2f2fe041
summary: along start uses the shared closed-issue leftover rule (closeout.done_leftovers); paths committed after the issue closed no longer block
issues_advanced: []
issues_completed: [bug--start-stale-done-leftovers]
decisions: []
files: [.along/ISSUES/bug--start-stale-done-leftovers.md, docs/topic--cli-reference.md, scripts/alongkit/commands/lifecycle.py, tests/test_start_guard.py]
---

# Session: Start stale done leftovers

## Summary
along start uses the shared closed-issue leftover rule (closeout.done_leftovers); paths committed after the issue closed no longer block

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: start-stale-done-leftovers
- 2026-12-23T21:00:59Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T21:01:08Z edit scripts/alongkit/commands/lifecycle.py
- 2026-12-23T21:01:40Z edit tests/test_start_guard.py (x2)
- 2026-12-23T21:02:40Z edit docs/topic--cli-reference.md
- 2026-12-23T21:02:43Z edit .along/ISSUES/bug--start-stale-done-leftovers.md
- 2026-12-23T21:07:32Z test pass (Pre-Commit Quality Gate)
