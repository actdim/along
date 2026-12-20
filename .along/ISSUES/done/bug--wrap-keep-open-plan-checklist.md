---
protocol: along
protocol_version: "4.9.1"
slug: wrap-keep-open-plan-checklist
type: bug
status: done
completed: 2026-12-20
priority: medium
created: 2026-12-20
updated: 2026-12-20
agent: antigravity
tags: [lifecycle, wrap, gate]
blocked_by: []
related: []
plan_status: approved
---

# Skip living-plan unchecked checklist gate when wrap keeps issue open

## Problem

`along wrap --keep-open` (and `--phase`, which sets `keep_open = True` and `status = "in-progress"` at `scripts/alongkit/lifecycle.py:1810-1812`) wraps a finished session and writes the session log + `HISTORY.md` entry while keeping multi-phase or operator-gated issues `in-progress`.

At `scripts/alongkit/lifecycle.py:1892-1893` and `1938`, the denial-blocker check and issue acceptance-criteria check (`entities.validate_issue_completion`) are already gated on `status in entities.DELIVERED_ISSUE_STATUSES` (`("done",)`). However, line `1956` checks `if has_blackboard:` unconditionally and rejects `plan.md` `- [ ]` items even when `--keep-open` / `--phase` keeps the issue open (or when closing as `cancelled` / `superseded` / `duplicate`). Existing partial-wrap tests in `tests/test_session_wrap_partial.py` did not initialize a blackboard and used a plan with no checklist items, masking the bug.

## Requirements
- REQ-1: `lifecycle.execute_wrap` MUST skip the living-plan unchecked checklist gate when `status not in entities.DELIVERED_ISSUE_STATUSES` (including `--keep-open`, `--phase`, `cancelled`, `superseded`, `duplicate`) while preserving the gate when closing an issue as `done`.
- REQ-2: Hermetic tests MUST verify that `along wrap` succeeds with an active blackboard and `- [ ]` items in `plan.md` under `--keep-open` and `--phase` (and non-delivered status), and still aborts without `--force-reason` when closing as `done`.

## Acceptance Criteria
- [x] `lifecycle.execute_wrap` gates the living-plan unchecked checklist check at `scripts/alongkit/lifecycle.py:1956` on `status in entities.DELIVERED_ISSUE_STATUSES`.
- [x] New hermetic regression tests cover active-blackboard `--keep-open` / `--phase` with unchecked `plan.md` items and preserve `done` rejection.
- [x] Automated tests passing (targeted tests + single full-suite `along wrap` run).
