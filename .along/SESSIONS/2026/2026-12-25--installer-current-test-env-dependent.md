---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: installer-current-test-env-dependent
agent: claude-code
branch: main
commit: 27febcb5
summary: install.same_path/under expand Windows 8.3 short names (links untouched); TestARealInstallIsCurrent runs the installer with the test interpreter on PATH and reports a missing manifest; short-name unit tests. Reproduced the CI failure with a short TEMP; full suite green.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [bug--installer-current-test-env-dependent]
decisions: []
files: [.along/ISSUES/bug--installer-current-test-env-dependent.md, scripts/alongkit/install.py, tests/test_installers.py]
---

# Session: Installer current test env dependent

## Summary
install.same_path/under expand Windows 8.3 short names (links untouched); TestARealInstallIsCurrent runs the installer with the test interpreter on PATH and reports a missing manifest; short-name unit tests. Reproduced the CI failure with a short TEMP; full suite green.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: installer-current-test-env-dependent
- 2026-12-25T20:34:35Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T20:35:07Z edit tests/test_installers.py (x3)
- 2026-12-25T20:35:38Z edit scripts/alongkit/install.py
- 2026-12-25T20:41:53Z edit .along/ISSUES/bug--installer-current-test-env-dependent.md (x3)
