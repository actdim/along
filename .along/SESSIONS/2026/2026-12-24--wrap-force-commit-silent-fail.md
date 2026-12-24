---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-24
slug: wrap-force-commit-silent-fail
agent: claude-code
branch: main
commit: 73e043e9
summary: A wrap forced past unchecked criteria records forced_close on the closed issue; validate_issue_completion (wrap, commit stub gate, doctor) waives only those items on that record, so the closing commit passes without -n; wrap refuses --force-reason for stubs before any write.
issues_advanced: []
issues_completed: [bug--wrap-force-commit-silent-fail]
decisions: []
files: [.along/ISSUES/bug--wrap-force-commit-silent-fail.md, docs/topic--domain-model.md, scripts/alongkit/entities/__init__.py, scripts/alongkit/entities/stubs.py, scripts/alongkit/lifecycle.py, tests/test_lifecycle_wrap.py]
---

# Session: Wrap force commit silent fail

## Summary
A wrap forced past unchecked criteria records forced_close on the closed issue; validate_issue_completion (wrap, commit stub gate, doctor) waives only those items on that record, so the closing commit passes without -n; wrap refuses --force-reason for stubs before any write.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: wrap-force-commit-silent-fail
- 2026-12-24T12:53:37Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-24T12:54:01Z edit scripts/alongkit/entities/stubs.py
- 2026-12-24T12:54:25Z edit scripts/alongkit/entities/__init__.py (x2)
- 2026-12-24T12:54:41Z edit scripts/alongkit/lifecycle.py (x3)
- 2026-12-24T12:56:54Z edit tests/test_lifecycle_wrap.py (x3)
- 2026-12-24T12:59:41Z edit docs/topic--domain-model.md (x3)
- 2026-12-24T13:04:09Z edit .along/ISSUES/bug--wrap-force-commit-silent-fail.md
