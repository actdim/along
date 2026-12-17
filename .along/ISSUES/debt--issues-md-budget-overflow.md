---
protocol: along
protocol_version: "4.9.1"
slug: issues-md-budget-overflow
type: debt
status: open
priority: high
created: 2026-12-17
updated: 2026-12-17
agent: antigravity
tags: [budget, projection, tests]
blocked_by: []
related: [debt--unified-repo-config-yaml]
---

# Resolve ISSUES.md 8192 B context budget overflow with large backlog

## Problem

As the open issue backlog grew, the compiled `.along/ISSUES.md` projection exceeded the 8192 B (`issues_md_bytes`) limit in `scripts/alongkit/budget.py` (reaching 8415+ B), causing `tests/test_context_budget.py::TestContextBudgetEngine::test_live_repo_budget_compliance` to fail on default/fallback test runs.

## Requirements
- REQ-1: Reduce `.along/ISSUES.md` compiled size or adjust projection layout (such as compacting per-item links, keeping full Backlog outside the mandatory active summary, or configuring repository `budget` overrides under `.along/config.yaml` once `debt--unified-repo-config-yaml` lands) without eroding session-start token discipline.
- REQ-2: Ensure `tests/test_context_budget.py::TestContextBudgetEngine::test_live_repo_budget_compliance` passes cleanly in default runs (`python .along/scripts/test.py -q`).

## Acceptance Criteria
- [ ] `along context-budget --check` reports `[PASS]` on all checks (`issues_md_bytes` and `mandatory_session_bytes`).
- [ ] `python .along/scripts/test.py tests/test_context_budget.py -q` passes with zero failures.
