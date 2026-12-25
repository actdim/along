---
protocol: along
protocol_version: "4.9.1"
slug: worktree-remove-revokes-approval
type: bug
status: done
completed: 2026-12-25
priority: high
created: 2026-12-24
updated: 2026-12-25
agent: claude-code
tags: [gates, plan-approval, worktree, hooks, false-positive]
blocked_by: []
related: [bug--worktree-start-remove-gaps]
plan_status: approved
---

# Removing a worktree erases the approve ledger, so the Stop hook revokes a real plan approval as forged

## Problem

Observed on 2026-12-24 with `bug--affected-mode-test-live-tree`, in one agent turn:

1. `along plan approve affected-mode-test-live-tree` ran inside `.along/worktrees/affected-mode-test-live-tree` after the user's explicit yes. Output: `Plan approved ... via: cli`.
2. The branch was merged with `along worktree merge affected-mode-test-live-tree --ff`.
3. `along worktree remove affected-mode-test-live-tree` removed the worktree.
4. The Stop hook printed `Ledger of 'affected-mode-test-live-tree' skipped: its session was purged (wrapped or archived).` and then `PLAN_REQUIRED [gate: require-plan-approval]: the plan for 'affected-mode-test-live-tree' was marked approved this turn without 'along plan approve' or the user's plan-mode approval; the approval was revoked.`

Afterwards `along plan status` shows `Approved: true` and `Issue plan: approved in the ticket, not confirmed on this machine`. The committed ticket says `plan_status: approved`, but source edits are blocked again.

Cause: the forged-approval check in `scripts/alongkit/hooks/predicates.py` (the revoke predicate around `_approved_since`) compares the turn-start approval baseline with the current state and looks for an `approve` event in the session ledger. `worktree remove` purged that session together with its ledger in the same turn, so the event is missing and a real approval is judged forged.

The message is also wrong: `along plan approve` did run. A missing or purged ledger is reported as a forgery.

## Requirements
- REQ-1: `along worktree remove` MUST NOT destroy the approve evidence of an issue that is still in progress (not wrapped). It keeps or moves the session ledger to the parent checkout, or records the approval where the Stop hook still finds it.
- REQ-2: The Stop hook MUST NOT revoke an approval as forged when the ledger it needs was purged in the same turn. It reports that case separately and does not call it a forgery.
- REQ-3: After `worktree merge` + `worktree remove` of an in-progress issue, `along plan status` in the parent checkout MUST show the approval as confirmed on this machine, so work continues there without approving again.

## Acceptance Criteria
- [x] Test: approve in a worktree, merge, remove in one turn; the Stop check does not revoke (REQ-1, REQ-2)
- [x] Test: a really forged approval (front matter flipped, no approve event, ledger present) is still revoked
- [x] Distinct hook message for a purged ledger (REQ-2)
- [x] `along plan status` confirms the approval in the parent checkout after remove (REQ-3)
- [x] `docs/topic--runtime-hooks-and-gates.md` describes approval evidence across worktree removal
- [x] Automated tests passing
