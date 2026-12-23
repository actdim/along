---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: ci-python-docker-tests-red
agent: claude-code
branch: main
commit: 84817a4e
summary: 'CI python job green on all six cells (run 51431321415): fixed nine CI-only failures (runtime-binary assumptions in tests, whole-second Stop turn stamps, case-sensitive PROTOCOL/HISTORY key match on Linux, POSIX spawn flags and git resolution, 3.11 argparse after --, Windows 3.13 isabs) and made the suite hide agent CLIs from PATH; docker stays with bug--dockerfile-version-check-fails.'
issues_advanced: []
issues_completed: [bug--ci-python-docker-tests-red]
decisions: []
files: [.along/ISSUES/bug--ci-python-docker-tests-red.md, docs/topic--setup-and-workflow.md, scripts/alongkit/closeout.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/hostconfig.py, scripts/alongkit/lifecycle.py, scripts/alongkit/proc.py, tests/conftest.py, tests/test_cli_argparse.py, tests/test_doctor_git_budget.py, tests/test_gates_traceability.py, tests/test_runner_antigravity.py, tests/test_runtime_path_guard.py, tests/test_webdev_orchestrator_e2e.py]
---

# Session: Ci python docker tests red

## Summary
CI python job green on all six cells (run 51431321415): fixed nine CI-only failures (runtime-binary assumptions in tests, whole-second Stop turn stamps, case-sensitive PROTOCOL/HISTORY key match on Linux, POSIX spawn flags and git resolution, 3.11 argparse after --, Windows 3.13 isabs) and made the suite hide agent CLIs from PATH; docker stays with bug--dockerfile-version-check-fails.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: ci-python-docker-tests-red
- 2026-12-23T19:59:24Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T20:01:03Z edit tests/test_webdev_orchestrator_e2e.py (x2)
- 2026-12-23T20:01:06Z edit tests/test_runner_antigravity.py
- 2026-12-23T20:01:48Z edit scripts/alongkit/proc.py
- 2026-12-23T20:02:09Z edit tests/test_doctor_git_budget.py (x2)
- 2026-12-23T20:02:12Z edit tests/test_cli_argparse.py
- 2026-12-23T20:02:22Z edit scripts/alongkit/hostconfig.py
- 2026-12-23T20:11:15Z edit scripts/alongkit/closeout.py (x4)
- 2026-12-23T20:11:21Z edit scripts/alongkit/lifecycle.py (x2)
- 2026-12-23T20:13:36Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-23T20:13:58Z edit tests/test_gates_traceability.py
- 2026-12-23T20:16:02Z edit tests/conftest.py (x2)
- 2026-12-23T20:16:22Z edit tests/test_runtime_path_guard.py
- 2026-12-23T20:25:01Z edit .along/ISSUES/bug--ci-python-docker-tests-red.md (x2)
- 2026-12-23T20:25:59Z edit docs/topic--setup-and-workflow.md
- 2026-12-23T20:26:49Z denied [test_before_stop] : Turn Completion Rejected [gate: test-before-stop]: Documentation files were modified in this session, but automated tests have not been executed afterward. R...
- 2026-12-23T20:27:58Z test pass (along test)
- 2026-12-23T20:44:06Z edit .along/ISSUES/bug--ci-python-docker-tests-red.md
