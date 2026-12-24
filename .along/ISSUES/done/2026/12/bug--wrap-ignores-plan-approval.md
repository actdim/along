---
protocol: along
protocol_version: "4.9.1"
slug: wrap-ignores-plan-approval
type: bug
status: done
completed: 2026-12-23
priority: high
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [gates, plan, wrap]
blocked_by: []
related: []
plan_status: approved
---

# along wrap closes an issue whose plan was never approved

## Problem

Observed in a user session on the root issue `bug--billing-ui-api-payload-shape`:

1. With no plan, `along wrap` refused: "no plan recorded".
2. A plan was written; `along plan approve` refused: "plan changed after the user's last message".
3. Right after that, `along wrap` closed the issue. `plan_status` never became `approved`.

The protocol says source edits unlock only after the user approves the plan, so an issue must
not close as delivered on a plan the user never approved.

## Cause

`scripts/alongkit/lifecycle.py` (wrap, step "a blackboard is never archived without its plan",
around line 1865) checks only `session.plan_recorded()`, which is
`not is_scaffold_plan(read_plan(...))` (`session.py`). Nothing in `lifecycle.py` or
`closeout.py` reads the blackboard `plan_approved` flag, an `approve` ledger event or the
issue's `plan_status`. `closeout.py` reports `plan_recorded` the same way, so
`along session` / closeout show "ready" for an unapproved plan too.

## Requirements
- REQ-1: `along wrap` MUST refuse to close an issue as delivered when its blackboard has a non-scaffold plan that is not approved (same source of truth as `along plan status`), naming the issue and pointing at `along plan approve`.
- REQ-2: `--force-reason` MUST keep working as the bypass for REQ-1 and be recorded in the wrap's forced list, like the other wrap checks.
- REQ-3: The closeout verdict (`closeout.py`) MUST report an unapproved plan as a blocker, not only a missing one.
- REQ-4: Closing as `cancelled` / `superseded` / `duplicate` MUST NOT require an approved plan.

## Acceptance Criteria
- [x] Test: plan written, approve refused, `along wrap` -> exit 2 with an "plan not approved" reason
- [x] Test: same with `--force-reason` -> wraps, reason recorded
- [x] Test: approved plan -> wraps as before
- [x] Closeout verdict lists the unapproved plan
- [x] Automated tests passing
