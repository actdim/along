# Plan: close the gaps in start --worktree and worktree remove

Issue: `bug--worktree-start-remove-gaps` (priority medium).
Execution Mode: Role-Based (CLI `commands/lifecycle.py`, `commands/worktree.py`, engine `alongkit/worktree.py`, tests, docs; more than 3 files across CLI and engine).
Related: `bug--worktree-remove-revokes-approval` also changes `worktree.remove_worktree` (rebinding before delete); keep the two changes in separate steps of that function.

## 1. Current state
- `commands/lifecycle.py` (`along start`): marks the ticket `in-progress` in the primary checkout (`entities.update_issue_frontmatter`), records the branch with `session.record_branch(repo_root, ...)` and prints `Work starts on branch '<primary branch>'`, and only then calls `worktree.create_worktree`, which runs `git worktree add -b along/<slug> <path> HEAD`. Uncommitted ticket files (and the `in-progress` edit itself) are not in HEAD, so the worktree lacks them (gap 1). The recorded branch is the primary's, while work happens on `along/<slug>`; the session dir is linked, so the guard reads that branch in both checkouts (gap 2).
- `worktree.remove_worktree`: with `force=False` (the CLI default) `git worktree remove` fails on a dirty tree; after four retries the code falls through to `shutil.rmtree`, which deletes the directory and any uncommitted work silently (gap 4) and leaves the git registration `prunable` (gap 3). `git branch -D along/<slug>` then fails because git still sees the branch checked out in that registration; `-D` would also delete an unmerged branch.

## 2. Change
1. Start (REQ-1): after `create_worktree`, copy the issue's ticket file and its `<key>/` folder (plan, notes) from the primary into the worktree when they are untracked or modified there, then run `along issue find`-equivalent resolution in the worktree; if it still fails, raise a `CommandError` naming the files and the fix (`commit the ticket, then along worktree create <slug>`). Copy rather than commit: start does not commit on the user's behalf.
2. Start (REQ-2): with `--worktree`, record the worktree branch (`along/<slug>`) via `session.record_branch` on the worktree path after creation, and print one line `Work happens on branch 'along/<slug>' in <path>; commits for '<slug>' are refused on another branch.` instead of the primary-branch line. Without `--worktree` the output stays as it is.
3. Remove (REQ-4): before any deletion, run `git status --porcelain` in the worktree; drop compiled projections (`.along/ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md`, `docs/INDEX.md`, the same list the projection gate uses) and Along runtime files (manifest, linked dirs). If anything remains and `--force` is not given, raise a `CommandError` listing the paths and the `--force` hint. Never reach `rmtree` with uncommitted changes unless `--force`.
4. Remove (REQ-3): after the directory is gone (including the `rmtree`/trash fallbacks), always run `git worktree prune`. Branch deletion: `git branch -d along/<slug>` (merged only) by default; if git refuses because it is unmerged, keep the branch and print a warning naming it and `git branch -D` as the user's choice; `--keep-branch` skips deletion. Same logic in the early-return path where the directory is already missing.
5. CLI output: `along worktree remove` reports what happened (registration pruned, branch deleted or kept and why, deferred directory).
6. Docs: `docs/topic--cli-reference.md` entries for `along start --worktree` (uncommitted ticket handling, branch line) and `along worktree remove` (dirty refusal, `--force`, merged-branch deletion, `--keep-branch`).

## 3. Verification
- New tests in `tests/test_worktree.py` / `tests/test_start_guard.py` on temp git repos: start --worktree with an uncommitted ticket -> issue resolves in the worktree (REQ-1); start output names `along/<slug>` and the commit guard accepts a commit there (REQ-2); remove after merge -> no entry in `git worktree list --porcelain`, branch gone; unmerged branch kept with warning (REQ-3); dirty non-projection file -> refusal listing it, `--force` removes; dirty projection only -> removes (REQ-4).
- `python .along/scripts/test.py tests/test_worktree.py tests/test_start_guard.py -q`, then the full suite `python .along/scripts/test.py -q`. Failures not caused by this change are reported and filed, not fixed here.

## 4. Close
- Commit via `/along-commit` (refs #worktree-start-remove-gaps).
- `along wrap worktree-start-remove-gaps --summary "..." --no-decisions`.

## Revision 2 (2026-12-25T15:15:07Z, along plan revise)

Reason: a single recorded branch would refuse either the worktree commits or the wrap commit; record both

Step 2.2 (REQ-2) changed: instead of re-recording the session branch as `along/<slug>`, `along start --worktree` keeps the start branch and records the worktree branch next to it (`worktree_branch`, `session.record_worktree_branch`); `session.branch_drift` accepts both. The session state is shared with the worktree, so a single recorded branch would refuse either the commits in the worktree or the wrap commit in the primary. Work ran in the main checkout without a worktree, at the user's request.
