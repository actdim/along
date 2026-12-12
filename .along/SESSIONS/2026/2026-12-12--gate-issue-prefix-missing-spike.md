---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-12
slug: gate-issue-prefix-missing-spike
agent: claude-code
branch: main
commit: 3e3205d5
summary: require-active-issue and _issue_frontmatter now take issue file prefixes from entities.ISSUE_TYPES (adds spike); regression test for bound spike open vs in-progress; full suite 2254 passed; installed copy refreshed via install.ps1.
issues_advanced: []
issues_completed: [bug--gate-issue-prefix-missing-spike]
decisions: []
files: [scripts/alongkit/hooks/predicates.py, tests/test_declarative_gates.py]
---

# Session: Gate issue prefix missing spike

## Summary
require-active-issue and _issue_frontmatter now take issue file prefixes from entities.ISSUE_TYPES (adds spike); regression test for bound spike open vs in-progress; full suite 2254 passed; installed copy refreshed via install.ps1.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: gate-issue-prefix-missing-spike
- 2026-12-12T00:01:35Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-12T00:02:39Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-12T00:03:28Z edit tests/test_declarative_gates.py
