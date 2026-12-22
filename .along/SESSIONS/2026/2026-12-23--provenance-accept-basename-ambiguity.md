---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: provenance-accept-basename-ambiguity
agent: claude-code
branch: main
commit: 4ecb82f0
summary: accept-drift refuses a source name matching several tracked sources (lists candidates, writes nothing); suffix matching on a / boundary; tests and docs updated.
milestone: v5.1.0-language-ecosystem-expansion
issues_advanced: []
issues_completed: [bug--provenance-accept-basename-ambiguity]
decisions: []
files: [docs/topic--cli-reference.md, docs/topic--llm-wiki-architecture.md, scripts/along_kb_sync.py, scripts/alongkit/provenance.py, tests/test_provenance.py]
---

# Session: Provenance accept basename ambiguity

## Summary
accept-drift refuses a source name matching several tracked sources (lists candidates, writes nothing); suffix matching on a / boundary; tests and docs updated.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: provenance-accept-basename-ambiguity
- 2026-12-22T23:25:34Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-22T23:25:51Z edit scripts/alongkit/provenance.py (x2)
- 2026-12-22T23:25:55Z edit scripts/along_kb_sync.py
- 2026-12-22T23:26:08Z edit tests/test_provenance.py
- 2026-12-22T23:30:59Z test pass (Pre-Commit Quality Gate)
- 2026-12-22T23:31:31Z edit docs/topic--llm-wiki-architecture.md
- 2026-12-22T23:31:34Z edit docs/topic--cli-reference.md
- 2026-12-22T23:36:49Z test FAIL (Pre-Commit Quality Gate)
