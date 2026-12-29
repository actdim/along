---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-29
slug: test-runner-uses-engine-venv
agent: unknown
branch: claude/project-thread-olyfgc
commit: a4ddce0
summary: along test runs Python tests with the project's interpreter (active environment, .venv, PATH), never Along's own; generated hooks hold no interpreter path and old ones are repaired; a missing pytest is named with its interpreter
issues_advanced: []
issues_completed: [bug--test-runner-uses-engine-venv]
decisions: []
---

# Session: Test runner uses engine venv

## Summary
along test runs Python tests with the project's interpreter (active environment, .venv, PATH), never Along's own; generated hooks hold no interpreter path and old ones are repaired; a missing pytest is named with its interpreter

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: test-runner-uses-engine-venv
- 2026-12-29T18:22:52Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-29T18:27:03Z plan recorded: revision 2 (along plan revise): The saved environment must not outlive the re-exec, and uv run changes PATH as well
