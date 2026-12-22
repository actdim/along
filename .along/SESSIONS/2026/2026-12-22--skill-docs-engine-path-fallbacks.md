---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-22
slug: skill-docs-engine-path-fallbacks
agent: claude-code
branch: main
commit: 6eed10ed
summary: 'SKILL.md fallbacks now point at ~/.along/bin/along_exec.py (dash, team; repo-root kb-search line removed). tests/test_skill_commands.py: static check plus --help for all 37 documented subcommands from an install-shaped flat copy. Filed bug--kb-help-runs-search. 2866 passed.'
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [debt--skill-docs-engine-path-fallbacks]
decisions: []
files: [.along/ISSUES/bug--kb-help-runs-search.md, .along/ISSUES/debt--skill-docs-engine-path-fallbacks.md, .along/ISSUES/debt--skill-docs-engine-path-fallbacks/plan.md, skills/along-kb-search/SKILL.md, tests/test_skill_commands.py]
---

# Session: Skill docs engine path fallbacks

## Summary
SKILL.md fallbacks now point at ~/.along/bin/along_exec.py (dash, team; repo-root kb-search line removed). tests/test_skill_commands.py: static check plus --help for all 37 documented subcommands from an install-shaped flat copy. Filed bug--kb-help-runs-search. 2866 passed.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: skill-docs-engine-path-fallbacks
- 2026-12-22T22:15:55Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-22T22:16:09Z edit skills/along-kb-search/SKILL.md
- 2026-12-22T22:19:00Z edit .along/ISSUES/bug--kb-help-runs-search.md
- 2026-12-22T22:19:41Z edit tests/test_skill_commands.py (x2)
- 2026-12-22T22:24:14Z edit .along/ISSUES/debt--skill-docs-engine-path-fallbacks/plan.md
- 2026-12-22T22:24:17Z edit .along/ISSUES/debt--skill-docs-engine-path-fallbacks.md
- 2026-12-22T22:29:00Z test pass (Pre-Commit Quality Gate)
