---
protocol: along
protocol_version: "4.9.1"
slug: worktree-merge-without-primary
type: feat
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [worktree, lifecycle, cli, concurrency]
blocked_by: []
related: [bug--worktree-start-remove-gaps, bug--worktree-remove-revokes-approval]
---

# along worktree merge integrates a worktree branch without touching the primary working copy

## Problem

Observed on 2026-12-24 with `bug--worktree-remove-revokes-approval`. The fix was committed in its worktree on branch `along/worktree-remove-revokes-approval` (`1d0507b7`). `along worktree merge worktree-remove-revokes-approval --ff`, run in the primary checkout, failed:

```text
[Error] Worktree merge failed: error: Your local changes to the following files would be overwritten by merge:
	docs/topic--runtime-hooks-and-gates.md
Please commit your changes or stash them before you merge.
```

Another session was working on `debt--installed-engine-drift` directly in the primary checkout, with about 35 uncommitted files, one of them the same doc. The worktree commit was already in git, but it could not reach `main`.

Cause: `worktree.merge_worktree` runs `git merge --ff-only` / `git merge --squash` in the primary checkout. `main` is checked out there, so git has to update that working copy, and it refuses while an overlapping file is dirty. The only integration path goes through a working copy that other sessions use. Worktree isolation covers the work, not the integration. Two workarounds are wrong:
- `git update-ref refs/heads/main` moves the ref without the working copy. The primary then looks as if it reverted the merged change, and the next commit there drops it.
- Pushing the branch straight to `origin/main` only moves the conflict to the other session's next pull.

`along worktree merge` also does not say before merging that the primary has uncommitted work of another live issue. Today the only signal is git's refusal.

## Requirements
- REQ-1: `along worktree merge <slug>` MUST check the primary checkout before merging and list the uncommitted paths that the merge would overwrite, each with the live issue that owns it (from session attribution), when such paths exist.
- REQ-2: `along worktree merge <slug>` MUST offer an integration path that does not write to the primary working copy: push the worktree branch and open a pull request (or merge on the remote), selected with a flag (for example `--via-remote`).
- REQ-3: After a remote integration, `along worktree merge` MUST NOT move the local branch that is checked out in the primary while that checkout has overlapping uncommitted changes. It MUST print the command that brings the local branch up to date once the checkout is clean.
- REQ-4: `along worktree merge <slug>` MUST NOT run `git update-ref` or `git stash` on a branch or working copy that another session uses.
- REQ-5: `along wrap <slug>` and `along worktree remove <slug>` MUST NOT discard a worktree branch whose commits are not reachable from the target branch locally or on the remote. They name the branch and the integration command.

## Acceptance Criteria
- [ ] Test: primary checkout with a dirty file that overlaps the worktree branch; `along worktree merge` lists the path and its owning issue and changes nothing (REQ-1, REQ-4)
- [ ] Test: `--via-remote` against a bare remote fixture pushes the branch and leaves the primary working copy and its checked-out branch untouched (REQ-2, REQ-3)
- [ ] Test: remove / wrap refuses an unintegrated worktree branch and names it (REQ-5)
- [ ] `docs/topic--cli-reference.md` documents the merge preflight and the remote path
- [ ] Automated tests passing
