---
protocol: along
protocol_version: "4.9.1"
slug: projection-protection-false-positive-staged
type: bug
status: open
priority: high
created: 2026-12-16
updated: 2026-12-16
agent: claude-code
tags: [gates, projections, pre-commit]
blocked_by: []
related: [bug--projection-protection-nested-subprojects]
plan_status: needs-approval
---

# projection_protection flags valid along issue sync output in staged mode (External Children)

## Problem
In staged mode the pre-commit projection_protection gate treats the `External Children:` rows that `along issue sync` writes into ISSUES.md as manual edits. Observed 2026-12-15 (commit 185eb51): a forced bypass with `--worktree clean` was needed.

## Requirements
- REQ-1: The pre-commit projection_protection gate MUST accept ISSUES.md output produced by `along issue sync` in staged mode.
- REQ-2: The gate MUST still reject a hand edit of a projection in staged mode.

## Acceptance Criteria
- [ ] Test: valid `along issue sync` output passes in staged mode
- [ ] Test: a hand-edited projection is rejected in staged mode
- [ ] Automated tests passing
- [ ] Automated tests passing
