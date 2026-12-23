---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: stop-hook-uncommitted-false-positives
agent: claude-code
branch: main
commit: 2e9c51aa
summary: "Stop hook no longer flags closed issues or other sessions' edits: leftovers skip projections and paths committed since the closing commit (same set as session list), turn snapshot compares content, other live sessions' paths are not charged"
issues_advanced: []
issues_completed: [bug--stop-hook-uncommitted-false-positives]
decisions: []
files: [.along/ISSUES/bug--stop-hook-uncommitted-false-positives.md, docs/topic--runtime-hooks-and-gates.md, scripts/alongkit/closeout.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/hooks/turnstate.py, tests/test_stop_hook_false_positives.py]
---

# Session: Stop hook uncommitted false positives

## Summary
Stop hook no longer flags closed issues or other sessions' edits: leftovers skip projections and paths committed since the closing commit (same set as session list), turn snapshot compares content, other live sessions' paths are not charged

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: stop-hook-uncommitted-false-positives
- 2026-12-23T17:56:40Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T17:59:04Z edit scripts/alongkit/hooks/turnstate.py (x3)
- 2026-12-23T17:59:53Z edit scripts/alongkit/closeout.py (x6)
- 2026-12-23T18:00:47Z edit scripts/alongkit/hooks/predicates.py (x3)
- 2026-12-23T18:01:41Z edit tests/test_stop_hook_false_positives.py
- 2026-12-23T18:03:31Z edit docs/topic--runtime-hooks-and-gates.md (x2)
- 2026-12-23T18:03:43Z edit .along/ISSUES/bug--stop-hook-uncommitted-false-positives.md
- 2026-12-23T18:09:26Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-23T18:15:47Z test pass (Pre-Commit Quality Gate)
