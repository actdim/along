---
protocol: along
protocol_version: "4.9.1"
slug: session-start-token-target
type: debt
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-22
updated: 2026-12-23
agent: claude-code
tags: []
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: []
plan_status: approved
---

# Mandatory session-start reads are ~8.1k tokens, target was under 3k

## Problem
`debt--session-start-context-budget` was closed with its main target unmet. On 2026-12-22 `along context-budget` reports about 8,139 tokens for the mandatory session-start reads (AGENTS.md ~2.1k, ISSUES.md ~1k, CONSTRAINTS.md ~5k) against the 3k goal. The byte check passes only because its limit is 36,864 B.

## Requirements
- REQ-1: Mandatory session-start reads MUST fit the target set in this issue (3k tokens, or a revised number recorded as an ADR with the reason).
- REQ-2: The budget check MUST measure the same unit as the target, so it fails when the target is exceeded.

## Acceptance Criteria
- [x] `along context-budget` reports the mandatory reads within the target. (evidence: `mandatory_session_tokens` 4,092 tok <= 4,500; target revised in ADR-2026-12-23--session-start-token-target-4500; `.along/CONSTRAINTS.md` lists ADR keys only, 3,842 B)
- [x] The check fails a fixture that exceeds it. (evidence: tests/test_context_budget.py::TestMandatorySessionTokens::test_fixture_over_token_target_fails)
- [x] Automated tests passing (evidence: `python .along/scripts/test.py`: 2880 passed, 24 skipped)
