---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: worktree-remove-revokes-approval
agent: claude-code
branch: main
commit: 162d16b8
summary: "Plan-approval evidence survives worktree removal: a removed worktree context resolves to the primary checkout (session.live_context), along worktree remove merges the worktree's plan-approvals.jsonl into the primary and rebinds sessions bound to it, and the Stop check reports a missing ledger instead of revoking the approval as forged."
issues_advanced: []
issues_completed: [bug--worktree-remove-revokes-approval]
decisions: []
files: [.along/ISSUES/feat--worktree-merge-without-primary.md, .along/worktrees/worktree-remove-revokes-approval/docs/topic--runtime-hooks-and-gates.md, .along/worktrees/worktree-remove-revokes-approval/scripts/alongkit/hooks/predicates.py, .along/worktrees/worktree-remove-revokes-approval/scripts/alongkit/session.py, .along/worktrees/worktree-remove-revokes-approval/scripts/alongkit/worktree.py, .along/worktrees/worktree-remove-revokes-approval/tests/test_worktree_approval.py]
---

# Session: Worktree remove revokes approval

## Summary
Plan-approval evidence survives worktree removal: a removed worktree context resolves to the primary checkout (session.live_context), along worktree remove merges the worktree's plan-approvals.jsonl into the primary and rebinds sessions bound to it, and the Stop check reports a missing ledger instead of revoking the approval as forged.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: worktree-remove-revokes-approval
- 2026-12-24T19:58:10Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-24T19:58:57Z step 1: pending -> in-progress
- 2026-12-24T20:01:17Z edit .along/worktrees/worktree-remove-revokes-approval/tests/test_worktree_approval.py
- 2026-12-24T20:01:48Z step 1: in-progress -> passed
- 2026-12-24T20:01:57Z step 2: pending -> in-progress
- 2026-12-24T20:02:13Z edit .along/worktrees/worktree-remove-revokes-approval/scripts/alongkit/session.py (x2)
- 2026-12-24T20:02:32Z edit .along/worktrees/worktree-remove-revokes-approval/scripts/alongkit/hooks/predicates.py (x2)
- 2026-12-24T20:03:07Z step 2: in-progress -> passed
- 2026-12-24T20:03:14Z step 3: pending -> in-progress
- 2026-12-24T20:03:44Z edit .along/worktrees/worktree-remove-revokes-approval/scripts/alongkit/session.py
- 2026-12-24T20:04:00Z edit .along/worktrees/worktree-remove-revokes-approval/scripts/alongkit/worktree.py (x3)
- 2026-12-24T20:05:03Z step 3: in-progress -> passed
- 2026-12-24T20:05:09Z step 4: pending -> in-progress
- 2026-12-24T20:05:34Z edit .along/worktrees/worktree-remove-revokes-approval/docs/topic--runtime-hooks-and-gates.md
- 2026-12-24T20:12:51Z step 4: in-progress -> passed
- 2026-12-24T23:06:14Z stop: 5 path(s) recorded by other sessions this turn were not counted
- 2026-12-24T23:28:54Z edit .along/ISSUES/feat--worktree-merge-without-primary.md
- 2026-12-25T11:23:19Z edit .along/worktrees/worktree-remove-revokes-approval/docs/topic--runtime-hooks-and-gates.md (x2)
- 2026-12-25T11:38:09Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 review: reproduction tests

VERDICT: PASS

- Added `tests/test_worktree_approval.py` (4 tests). Before the fix: approve + ff merge + remove in one turn is revoked with the incident's PLAN_REQUIRED message; the missing-ledger case is revoked as forged; `session.live_context` does not exist. The forged case with the ledger present is revoked (passes, must stay so).
- Cause confirmed: the binding and the turn baseline keep ctx `.along/worktrees/<slug>`; after remove that path is gone, `load_events` returns nothing. Second cause for REQ-3: `plan_approvals.jsonl` lives in the worktree's own `.along/.session/` (only `.session/<slug>` is linked), so remove loses it.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: worktree, path: .along/worktrees/worktree-remove-revokes-approval]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (expected FAIL before fix) [python .along/scripts/test.py tests/test_worktree_approval.py -q]
- Diff Scope Audit: EXECUTED (PASS) [one new test file]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3 covered by tests]
- Blast Radius: SKIPPED (test-only step)
- Documentation Parity: SKIPPED (no public interface change)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 review: resolve vanished worktree contexts; missing ledger is not a forgery

VERDICT: PASS

- `session.live_context(ctx)`: returns `ctx`, or its primary checkout when `ctx` is `<primary>/.along/worktrees/<name>` (or legacy `.agents/`) and no longer exists. Used in `binding_context` and at the top of `append_event` (no more "its session was purged" for a removed worktree).
- `hooks/predicates.py::_revoke_forged_approval`: baseline ctx resolved via `live_context`; when the judged session dir is missing, a stderr notice names the slug and the missing ledger path, and the approval is not revoked (REQ-2). Ledger present + no approve event: still revoked.
- Tests: 3 of 4 in `tests/test_worktree_approval.py` pass; the remaining assertion (REQ-3, `issue_plan_state == ready` in the parent) belongs to step 3.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: worktree]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS for step scope) [tests/test_worktree_approval.py]
- Diff Scope Audit: EXECUTED (PASS) [session.py, hooks/predicates.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-2; REQ-1 read side]
- Blast Radius: DEGRADED (PASS) [static search: binding_context callers (resolve_bound, get_session_phase, gates) get the same path for existing contexts; only vanished worktree paths change]
- Documentation Parity: SKIPPED (step 4)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 review: worktree remove carries approval evidence to the primary

VERDICT: PASS

- `session.merge_plan_approvals(src_root, dst_root)`: merges the worktree's `.along/.session/plan-approvals.jsonl` into the primary (dedupe, ordered by `at`).
- `session.rebind_context(repo_root, old_ctx, new_ctx)`: bindings whose context is the worktree point at the primary; approval fields unchanged.
- `worktree.remove_worktree` calls both (`_carry_approvals`) right after `_flush_session_state`, before any deletion; failures print a warning and do not stop the remove.
- Tests: `tests/test_worktree_approval.py` 4/4 (REQ-1, REQ-2, REQ-3), `tests/test_worktree.py`, `tests/test_autonomous_gate_profile.py`: 68 tests OK.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: worktree]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [68 tests]
- Diff Scope Audit: EXECUTED (PASS) [session.py, worktree.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-3]
- Blast Radius: DEGRADED (PASS) [static search: remove_worktree callers are the CLI and the WorktreeManager wrapper; the new helpers have no other callers]
- Documentation Parity: SKIPPED (step 4)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Step 4 review: docs and full verification

VERDICT: PASS

- `docs/topic--runtime-hooks-and-gates.md` section 2.6: new bullet "Forged approvals and worktrees" (context resolution, approval log merge and rebinding on remove, missing ledger reported and not revoked); `updated` bumped.
- Full suite in the worktree: `python .along/scripts/test.py -q` -> 2966 passed, 24 skipped, 1195 subtests passed; runner self-tests OK.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: worktree, path: .along/worktrees/worktree-remove-revokes-approval]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [full suite]
- Diff Scope Audit: EXECUTED (PASS) [docs, predicates.py, session.py, worktree.py, new test file]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3; acceptance: docs updated]
- Blast Radius: DEGRADED (PASS) [static search; full suite green]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS) [no non-ASCII in changed files]
