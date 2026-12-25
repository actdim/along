---
protocol: along
protocol_version: "4.9.1"
slug: worktree-start-remove-gaps
type: bug
status: done
completed: 2026-12-25
priority: medium
created: 2026-12-24
updated: 2026-12-25
agent: claude-code
tags: [worktree, lifecycle, cli]
blocked_by: []
related: [bug--worktree-remove-revokes-approval]
plan_status: approved
---

# along start --worktree misses an uncommitted ticket and worktree remove leaves git state behind

## Problem

Observed on 2026-12-24 with `bug--affected-mode-test-live-tree`:

1. **Uncommitted ticket is not in the worktree.** The ticket was created with `along issue create` and was still uncommitted when `along start affected-mode-test-live-tree --worktree` ran. The worktree is cut from HEAD, so it did not contain the ticket: `along issue find affected-mode-test-live-tree` inside the worktree answered `No issue matching ... found`. Start gave no warning. The ticket had to be committed on `main` by hand and the worktree branch fast-forwarded.
2. **Contradictory start output.** `along start --worktree` printed `Work starts on branch 'main'; commits for 'affected-mode-test-live-tree' are refused on another branch.` and then created the worktree on branch `along/affected-mode-test-live-tree`. It is unclear which branch the commit guard expects.
3. **Remove leaves git state behind.** `along worktree remove affected-mode-test-live-tree` printed `Successfully removed worktree`, but `git worktree list` still listed the path as `prunable`, and the merged branch `along/affected-mode-test-live-tree` was kept. It took `git worktree prune` and `git branch -d` by hand.
4. **Remove drops uncommitted changes silently.** The worktree had a modified `.along/ISSUES.md` when it was removed. Nothing warned about it. Here it was a recompilable projection, but the same path would drop real work.

## Requirements
- REQ-1: `along start <slug> --worktree` MUST make the issue available in the new worktree when the ticket (or its folder) is uncommitted in the parent checkout, or refuse with a message that says how to fix it.
- REQ-2: `along start --worktree` output MUST name the branch the commit guard binds to, consistent with the worktree branch.
- REQ-3: `along worktree remove` MUST leave no git worktree registration behind, and MUST delete the branch once it is merged unless `--keep-branch` is given.
- REQ-4: `along worktree remove` MUST refuse when the worktree has uncommitted changes outside compiled projections, unless `--force` is given, and MUST list those paths.

## Acceptance Criteria
- [x] Test: start --worktree with an uncommitted ticket; `along issue find` works in the worktree, or start refuses with guidance (REQ-1)
- [x] Start output names the bound branch consistently (REQ-2)
- [x] Test: after remove, `git worktree list` has no entry and a merged branch is gone (REQ-3)
- [x] Test: remove refuses on a dirty non-projection file and lists it; `--force` removes (REQ-4)
- [x] `docs/topic--cli-reference.md` updated for start --worktree and worktree remove
- [x] Automated tests passing
