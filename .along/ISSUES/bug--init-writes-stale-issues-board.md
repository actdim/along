---
protocol: along
protocol_version: "4.9.1"
slug: init-writes-stale-issues-board
type: bug
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [init, projections]
blocked_by: []
related: []
---

# along init writes an ISSUES.md that differs from the compiled board

## Problem
`along init` writes the board from the constant `ISSUES_BOARD` (`scripts/along_init.py:50`), without the `<!-- No active issues -->` comments that `compile_issues_board` produces (`scripts/alongkit/entities/projections.py:218`). After the init commit, the first `Stop` hook recompiles the board and leaves an uncommitted change in a clean repository.

## Requirements
- REQ-1: `along init` MUST write `.along/ISSUES.md` with the output of the board compiler.

## Acceptance Criteria
- [ ] After `along init` and a commit, `along issue sync` leaves the working tree clean (test).
- [ ] Automated tests passing
