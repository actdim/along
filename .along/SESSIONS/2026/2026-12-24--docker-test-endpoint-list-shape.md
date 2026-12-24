---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-24
slug: docker-test-endpoint-list-shape
agent: claude-code
branch: main
commit: 9f467b28
summary: Container test reads along inference show --json endpoints as the list the CLI prints, indexed by name; opt-in container suite passes (15 passed, 5 live-inference skipped); full suite green.
issues_advanced: []
issues_completed: [bug--docker-test-endpoint-list-shape]
decisions: []
files: [.along/ISSUES/bug--docker-test-endpoint-list-shape.md, tests/test_docker_image_integration.py]
---

# Session: Docker test endpoint list shape

## Summary
Container test reads along inference show --json endpoints as the list the CLI prints, indexed by name; opt-in container suite passes (15 passed, 5 live-inference skipped); full suite green.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: docker-test-endpoint-list-shape
- 2026-12-24T11:38:14Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-24T11:38:22Z edit tests/test_docker_image_integration.py
- 2026-12-24T11:44:12Z edit .along/ISSUES/bug--docker-test-endpoint-list-shape.md
