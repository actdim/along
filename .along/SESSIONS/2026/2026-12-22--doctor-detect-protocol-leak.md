---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-22
slug: doctor-detect-protocol-leak
agent: claude-code
branch: main
commit: bf33d1a5
summary: 'along doctor warns [WARN: protocol-leak] on legacy docs/topic--along-protocol.md (managed or unmarked, no delete advice for unmarked) and on INDEX.md/llms.txt/llms-full.txt that link or inline it, prints the along update + kb-sync fix, [OK] when clean; runs in full doctor and --docs. 5 tests; 2861 passed.'
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [feat--doctor-detect-protocol-leak]
decisions: []
files: [.along/ISSUES/feat--doctor-detect-protocol-leak.md, .along/ISSUES/feat--doctor-detect-protocol-leak/plan.md, docs/topic--cli-reference.md, scripts/alongkit/commands/doctor.py, tests/test_doctor_protocol_leak.py]
---

# Session: Doctor detect protocol leak

## Summary
along doctor warns [WARN: protocol-leak] on legacy docs/topic--along-protocol.md (managed or unmarked, no delete advice for unmarked) and on INDEX.md/llms.txt/llms-full.txt that link or inline it, prints the along update + kb-sync fix, [OK] when clean; runs in full doctor and --docs. 5 tests; 2861 passed.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: doctor-detect-protocol-leak
- 2026-12-22T22:07:48Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-22T22:09:01Z edit scripts/alongkit/commands/doctor.py (x3)
- 2026-12-22T22:09:27Z edit tests/test_doctor_protocol_leak.py
- 2026-12-22T22:10:07Z edit docs/topic--cli-reference.md
- 2026-12-22T22:14:37Z edit .along/ISSUES/feat--doctor-detect-protocol-leak/plan.md
- 2026-12-22T22:14:40Z edit .along/ISSUES/feat--doctor-detect-protocol-leak.md
