---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: linux-test-run-gaps
agent: claude-code
branch: main
commit: 1be16d1d
summary: "The test suite no longer depends on the machine: testenv.start_run removes the host's engine variables and puts a stand-in for uvx first on PATH. docker/run-tests.sh runs the full suite in a throwaway Linux container; 3062 passed on python:3.12-slim, 3069 on Windows."
issues_advanced: []
issues_completed: [debt--linux-test-run-gaps]
decisions: []
files: [.along/ISSUES/debt--linux-test-run-gaps.md, CHANGELOG.md, docker/run-tests.sh, docs/topic--setup-and-workflow.md, scripts/alongkit/testenv.py, tests/test_testenv.py]
---

# Session: Linux test run gaps

## Summary
The test suite no longer depends on the machine: testenv.start_run removes the host's engine variables and puts a stand-in for uvx first on PATH. docker/run-tests.sh runs the full suite in a throwaway Linux container; 3062 passed on python:3.12-slim, 3069 on Windows.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: linux-test-run-gaps
- 2026-12-25T01:43:03Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T01:44:09Z edit scripts/alongkit/testenv.py (x6)
- 2026-12-25T01:44:51Z edit tests/test_testenv.py (x3)
- 2026-12-25T01:55:31Z edit docker/run-tests.sh (x6)
- 2026-12-25T01:56:23Z edit docs/topic--setup-and-workflow.md (x2)
- 2026-12-25T01:56:43Z edit CHANGELOG.md
- 2026-12-25T01:57:14Z edit .along/ISSUES/debt--linux-test-run-gaps.md
- 2026-12-25T02:01:51Z test pass (Pre-Commit Quality Gate)
