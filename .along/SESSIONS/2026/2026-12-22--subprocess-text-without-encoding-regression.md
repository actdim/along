---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-22
slug: subprocess-text-without-encoding-regression
agent: claude-code
branch: main
commit: a30651fd
summary: 16 capturing subprocess calls (graph engines, devenv, daemon, deepseek/opencode runners) now decode with encoding=utf-8, errors=replace; AST guard test in test_alongkit fails on any new text=True call without encoding= in scripts/. 2853 tests passed.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [bug--subprocess-text-without-encoding-regression]
decisions: []
files: [.along/ISSUES/bug--subprocess-text-without-encoding-regression.md, tests/test_alongkit.py]
---

# Session: Subprocess text without encoding regression

## Summary
16 capturing subprocess calls (graph engines, devenv, daemon, deepseek/opencode runners) now decode with encoding=utf-8, errors=replace; AST guard test in test_alongkit fails on any new text=True call without encoding= in scripts/. 2853 tests passed.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: subprocess-text-without-encoding-regression
- 2026-12-22T21:34:24Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-22T21:35:12Z edit tests/test_alongkit.py
- 2026-12-22T21:40:34Z edit .along/ISSUES/bug--subprocess-text-without-encoding-regression.md
