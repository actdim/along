---
protocol: along
protocol_version: "4.9.1"
slug: worktree-lifecycle-context-gaps
type: bug
status: done
completed: 2026-12-19
priority: medium
created: 2026-12-16
updated: 2026-12-19
agent: antigravity
tags: [worktree, tests, wrap, lifecycle]
blocked_by: [bug--nested-subproject-test-run]
related: []
plan_status: approved
---

# Worktree mode breaks affected test attribution, along wrap from worktree, and merge-to-wrap flow

Observed 2026-12-16 while executing `debt--test-runner-affected-mode` in an isolated worktree created via `along start <slug> --worktree` (`.along/worktrees/<slug>`).

## Problem
1. **`along test --affected` collects and formats paths against the primary repo instead of the active worktree** (`scripts/alongkit/lifecycle.py`, `run_lifecycle_command`):
   - `session.resolve_bound(repo_root, bound_key)` returns `ctx_root` (the primary repo holding `.along/.session`), so `repo.working_tree_changes(ctx_root)` inspects the primary working tree instead of the worktree `repo_root`. Unattributed edits inside the worktree are missed while unrelated dirty files in the primary tree leak into `ALONG_ATTRIBUTED_FILES`.
   - Attributed paths are canonicalized relative to `ctx_root`, producing `.along/worktrees/<slug>/...` paths even though `.along/scripts/test.py` runs inside the worktree `repo_root`. Without worktree-prefix stripping in the repo hook, test runners treat `.along/worktrees/...` as `.along/` state and fall back to the full test suite.
2. **`along wrap` fails when invoked inside a worktree** (`scripts/along_wrap.py`):
   - `repo.find_repo_root()` resolves to the worktree directory, whereas `along start --worktree` and `along plan draft` store `.along/ISSUES/<key>/plan.md` and `.along/.session/<slug>` in the primary repository. Running `along wrap <slug> --dry-run` from inside the worktree aborts with `[Error] Wrap aborted: no plan recorded for '<slug>'`.
3. **Merge-to-wrap flow friction** (`scripts/alongkit/commands/worktree.py`, `scripts/alongkit/worktree.py`):
   - `along worktree merge <slug>` defaults to `strategy="squash"` when given a single argument (`len(sub_args) == 1`), staging changes without committing. Running `along wrap` immediately afterwards is blocked by `worktree.close_blockers` (`branch 'along/<slug>' has changes not in HEAD`) until an explicit `along commit` runs on the primary branch.

## Requirements
- REQ-1: `alongkit.lifecycle.run_lifecycle_command` in `affected` mode MUST collect `working_tree_changes(repo_root)` from the active worktree when running inside a worktree, and strip `.along/worktrees/<slug>/` prefixes when normalizing paths for `ALONG_ATTRIBUTED_FILES` relative to `repo_root`.
- REQ-2: `along wrap` MUST either resolve the primary repository context automatically when invoked inside an active worktree (or block with an explicit message pointing to the primary repository path and merge/commit steps) rather than reporting a false missing-plan error.
- REQ-3: `along worktree merge` / `along wrap` guidance MUST make the squash-then-commit requirement explicit (or support committing/closing cleanly without forcing a misleading intermediate blocker after `along worktree merge`).

## Open Questions (For Maintainer Review Before Planning)
- **Q1 (`along wrap` from inside worktree)**: Auto-resolve primary repo context transparently vs fail fast with an explicit redirect hint?
- **Q2 (`along worktree merge` default strategy)**: Keep squash-staging (requiring explicit `along commit`) vs committing/fast-forwarding or letting `along wrap` complete post-squash cleanly?

## Acceptance Criteria
- [x] `along test --affected` inside a worktree writes worktree-relative `ALONG_ATTRIBUTED_FILES` paths from the worktree's working tree and session attribution.
- [x] `along wrap` invoked inside a worktree handles or clearly redirects to the primary repository without a false missing-plan error.
- [x] Hermetic tests cover worktree `ALONG_ATTRIBUTED_FILES` path resolution and `along wrap` worktree context handling.
- [x] Passes `along sanitize --check` and full test suite.
