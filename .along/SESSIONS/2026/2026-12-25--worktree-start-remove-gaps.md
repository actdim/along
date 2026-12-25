---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: worktree-start-remove-gaps
agent: claude-code
branch: main
commit: 4928ea6c
summary: along start --worktree copies an uncommitted ticket and its folder into the new worktree (or refuses with the fix) and names the worktree branch; the commit guard accepts the worktree branch and the start branch. along worktree remove refuses uncommitted work outside projections unless --force, always prunes the git registration, and deletes the branch once merged (an unmerged one is kept with a warning).
issues_advanced: []
issues_completed: [bug--worktree-start-remove-gaps]
decisions: []
files: [docs/topic--cli-reference.md, scripts/alongkit/commands/lifecycle.py, scripts/alongkit/commands/worktree.py, scripts/alongkit/session.py, scripts/alongkit/worktree.py, tests/test_worktree.py]
---

# Session: Worktree start remove gaps

## Summary
along start --worktree copies an uncommitted ticket and its folder into the new worktree (or refuses with the fix) and names the worktree branch; the commit guard accepts the worktree branch and the start branch. along worktree remove refuses uncommitted work outside projections unless --force, always prunes the git registration, and deletes the branch once merged (an unmerged one is kept with a warning).

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: worktree-start-remove-gaps
- 2026-12-25T15:04:13Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T15:04:59Z step 1: pending -> in-progress
- 2026-12-25T15:05:29Z edit scripts/alongkit/worktree.py (x3)
- 2026-12-25T15:05:39Z edit scripts/alongkit/commands/worktree.py
- 2026-12-25T15:06:12Z edit tests/test_worktree.py
- 2026-12-25T15:07:03Z step 1: in-progress -> passed
- 2026-12-25T15:07:08Z step 2: pending -> in-progress
- 2026-12-25T15:07:35Z edit scripts/alongkit/worktree.py
- 2026-12-25T15:08:01Z edit scripts/alongkit/commands/lifecycle.py (x3)
- 2026-12-25T15:08:20Z edit scripts/alongkit/session.py
- 2026-12-25T15:08:23Z edit scripts/alongkit/commands/lifecycle.py
- 2026-12-25T15:08:38Z edit tests/test_worktree.py
- 2026-12-25T15:10:41Z step 2: in-progress -> passed
- 2026-12-25T15:10:43Z step 3: pending -> in-progress
- 2026-12-25T15:11:04Z edit docs/topic--cli-reference.md (x2)
- 2026-12-25T15:15:07Z plan recorded: revision 2 (along plan revise): a single recorded branch would refuse either the worktree commits or the wrap commit; record both
- 2026-12-25T15:15:23Z step 3: in-progress -> passed

### Review step-1

#### Step 1 review: worktree remove refuses dirty work, prunes, deletes merged branch

VERDICT: PASS

- `worktree.remove_worktree`: with `force=False` it raises `WorktreeDirtyError` (paths listed) when `uncommitted_paths` finds changes outside compiled projections (`closeout.PROJECTION_FILES`, `DECISIONS.md`, `CONSTRAINTS.md`) and Along runtime files (manifest, `.along/.session/`); parsed from `git status --porcelain -z` (REQ-4). After the directory is gone it always runs `git worktree prune` (REQ-3). Branch: `git branch -d` first; an unmerged branch is kept with a warning, or deleted with `-D` under `force` (daemon and wrap keep their behaviour) (REQ-3).
- `commands/worktree.py remove`: the refusal becomes a `CommandError` listing the paths and the `--force` hint.
- New tests in `tests/test_worktree.py::TestWorktreeLifecycleHardening`: remove after ff merge (no registration, branch gone), unmerged branch kept without force, dirty refusal + `--force`, projection-only dirt removes. 38 tests OK.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_worktree.py]
- Diff Scope Audit: EXECUTED (PASS) [worktree.py, commands/worktree.py, tests/test_worktree.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [static search: callers CLI (force from flag), wrap lifecycle.py:2341 (default force=True, runs only with no close_blockers), daemon (force=True)]
- Documentation Parity: SKIPPED (step 3)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 review: start --worktree carries the ticket and names the branch

VERDICT: PASS

- `worktree.carry_issue_files`: copies the ticket and its folder from the primary into the new worktree where they are missing or differ (uncommitted ticket, the `in-progress` edit start made) (REQ-1).
- `commands/lifecycle.py::_prepare_worktree_issue`: runs after `create_worktree`; prints the copied files; refuses with the fix (commit the ticket, remove the worktree, start again) if the issue still does not resolve in the worktree (REQ-1).
- Branch guard (REQ-2): with `--worktree` the start-branch line is not printed; after the worktree exists one line names the worktree branch and the start branch. The session state (shared with the worktree) records `worktree_branch` (`session.record_worktree_branch`); `session.branch_drift` accepts the start branch and the worktree branch, so commits in the worktree and the wrap commit in the primary both pass, any other branch is refused. Plan revision: the plan said to re-record the branch as the worktree branch; that would refuse the wrap commit on the start branch, so both are recorded instead (within REQ-2).
- Degraded (cross-OS) path still prints the start-branch line.
- Tests: new `test_13b_start_worktree_carries_uncommitted_ticket_and_names_branch`; `tests/test_worktree.py`, `tests/test_worktree_approval.py`, `tests/test_start_guard.py`: 50 tests OK.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [50 tests]
- Diff Scope Audit: EXECUTED (PASS) [commands/lifecycle.py, session.py, worktree.py, tests/test_worktree.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: DEGRADED (PASS) [static search: branch_drift callers gitgates.check_branch_drift and predicates head_switch_drift; both only gain the extra accepted branch]
- Documentation Parity: SKIPPED (step 3)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 review: docs and full verification

VERDICT: PASS

- `docs/topic--cli-reference.md`: `along start --worktree` (ticket carried into the worktree, refusal with the fix, the branch line and the two accepted branches) and `along worktree remove` (dirty refusal and `--force`, always prunes, merged branch deleted, unmerged kept with a warning, `--keep-branch`); `updated` bumped.
- Plan revision 2 recorded (`along plan revise`): both branches recorded instead of switching the recorded branch.
- Full suite: `python .along/scripts/test.py -q` -> 3085 passed, 24 skipped, 1260 subtests passed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [full suite]
- Diff Scope Audit: EXECUTED (PASS) [docs/topic--cli-reference.md, worktree.py, commands/worktree.py, commands/lifecycle.py, session.py, tests/test_worktree.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [static search; full suite green]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)
