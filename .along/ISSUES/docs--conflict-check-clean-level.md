---
protocol: along
protocol_version: "4.9.1"
slug: conflict-check-clean-level
type: docs
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [docs, cli]
blocked_by: []
related: []
---

# CLI reference lists a CLEAN level that conflict-check never returns

## Problem
`docs/topic--cli-reference.md` lists the risk levels `CLEAN`, `LOW`, `MEDIUM`, `HIGH` and `UNKNOWN` for `along conflict-check`. `scripts/alongkit/conflict_check.py` never sets `CLEAN`: branches without overlapping files get `LOW`.

## Requirements
- REQ-1: The risk levels in `docs/topic--cli-reference.md` MUST equal the levels that `conflict_check.py` returns.

## Acceptance Criteria
- [ ] Documentation and code name the same levels, checked by a test.
- [ ] Automated tests passing
