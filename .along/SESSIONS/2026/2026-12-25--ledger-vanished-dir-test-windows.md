---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: ledger-vanished-dir-test-windows
agent: claude-code
branch: main
commit: 877c6aa0
summary: Vanished-dir ledger test compares canonical paths, so its open patch fires when append_event reaches the events file through live_context's realpath under a Windows 8.3 short TEMP; reproduced the CI failure locally with a short TEMP.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [bug--ledger-vanished-dir-test-windows]
decisions: []
files: [.along/ISSUES/bug--ledger-vanished-dir-test-windows.md, tests/test_session_ledger_dirs.py]
---

# Session: Ledger vanished dir test windows

## Summary
Vanished-dir ledger test compares canonical paths, so its open patch fires when append_event reaches the events file through live_context's realpath under a Windows 8.3 short TEMP; reproduced the CI failure locally with a short TEMP.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: ledger-vanished-dir-test-windows
- 2026-12-25T21:05:50Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T21:06:00Z edit tests/test_session_ledger_dirs.py
- 2026-12-25T21:14:27Z test pass (Pre-Commit Quality Gate)
- 2026-12-25T21:14:48Z edit .along/ISSUES/bug--ledger-vanished-dir-test-windows.md
