# Plan: staged projection_protection sees the same subproject children as `along issue sync`

Execution Mode: Direct
Order: 4
Depends on: none (touches no hook module; independent of Orders 2, 3, 5, 6)
Touches: scripts/alongkit/gitgates.py, tests/test_git_gate_enforcement.py

## Problem & Root Cause (verified in code)

Ticket status check (stale in part):
- The shape the ticket describes (a parent `.along/ISSUES.md` with `External Children:` rows, staged mode fails,
  `--worktree` passes) was fixed on 2026-12-15 23:51 by commit `8a31a508` under
  `bug--projection-protection-nested-subprojects` (done): `_snapshot_from_index()` (`gitgates.py` ~lines 231-240)
  now checks out every tracked `.along/` file at or below the staged roots (`_is_along_under_roots()`, ~lines
  217-228), and `tests/test_git_gate_enforcement.py::test_projection_protection_includes_nested_subproject_external_children`
  (~lines 290-370) covers staged, worktree and range modes.
- The incident commit `185eb51` named in the ticket is not in this repository's history (`git show 185eb51` fails),
  so the incident may come from another repository running an engine older than `8a31a508`.

Remaining defect found while verifying (same symptom, same bypass):
- `compile_issues_board()` (`entities/projections.py` ~lines 70-90) finds children through
  `repo.find_agent_contexts(repo_root)` (`repo.py` ~lines 667-685), which walks into nested git repositories (it
  skips only ignored and hidden dirs, unlike `find_package_doc_roots()` which stops at a nested `.git`). So
  `along issue sync` writes `External Children:` rows for children that live in a nested git repository (an
  independent repo or submodule inside the workspace, which AGENTS.md treats as a subproject).
- `_snapshot_from_index()` builds its snapshot from the root repository's `git ls-files`, which never lists files of a
  nested repository. The recompile in the snapshot drops those rows, `stale_projections()` (~lines 370-394) reports
  the staged board as stale: false positive in staged mode only. `_snapshot_from_tree()` (~lines 321-341) uses
  `find_agent_contexts()` and copies them, so `--worktree` passes, which matches the ticket's "bypass with
  `--worktree` clean".
- `sync_index_projections()` (~lines 243-318, `along git sync`) has the same blind spot: it would stage a board
  without those rows.

## Design / Decisions

- D1. Step 1 first reproduces both shapes on HEAD. If the nested-git shape does not reproduce either, the plan stops
  after Step 1: the repro tests are kept, and the ticket is closed as fixed by `bug--projection-protection-nested-subprojects`.
- D2. Fix: in index-based snapshots, the `.along/ISSUES/` trees of agent contexts that live inside a NESTED git
  repository under a staged root are copied from the working tree (read-only copy into the temp snapshot). Reason:
  those files can never be part of this commit, and the working tree is exactly what `along issue sync` read when it
  wrote the board. Contexts tracked by this repository keep coming from the index (no change).
- D3. Only `ISSUES/` (with `done/`) is copied for nested-repo contexts: children feed only `ISSUES.md`;
  `DECISIONS.md` and `CONSTRAINTS.md` compile from the context's own records.
- D4. REQ-2 (hand edit still rejected) is unchanged: the parent board itself always comes from the index.

## Steps

### Step 1: Repro tests (red first)
**Files**: tests/test_git_gate_enforcement.py
- `test_staged_sync_output_with_children_passes` (ticket shape, same repo): expected green on HEAD; keeps the
  regression of `8a31a508` pinned under this ticket's name (REQ-1).
- `test_staged_sync_output_with_nested_git_children_passes`: parent issue in the root repo; child with
  `parent: feat--<slug>` in `sub/.along/ISSUES/` where `sub/` is its own `git init` repository (ignored by the root
  via `.gitignore`, the common layout); `entities.sync_issues_board(sub)` then `entities.sync_issues_board(root)`;
  stage the parent change; assert `gitgates.check_pre_commit(root) == []` and `along gates check --json` prints `[]`.
  Expected red on HEAD.
- `test_staged_hand_edit_still_rejected`: append a line to the staged `ISSUES.md` by hand -> `projection_protection`
  violation in staged mode (REQ-2).

### Step 2: Nested-repo contexts in index snapshots
**Files**: scripts/alongkit/gitgates.py
- New helper `_nested_repo_contexts(repo_root, roots) -> List[str]`: relative paths of
  `repo.find_agent_contexts(<root dir>)` results that have a `.git` entry in themselves or in a directory between the
  staged root and themselves (walk up with `os.path.exists(os.path.join(d, ".git"))`, stopping at `repo_root`).
- New helper `_overlay_nested_issue_trees(repo_root, roots, dest)`: for each such context, if
  `<ctx>/.along/ISSUES` exists and `dest/<ctx>/.along` does not, `shutil.copytree(src, dst, ignore=_SNAPSHOT_IGNORE)`
  of `ISSUES/` only (D3).
- Call it at the end of `_snapshot_from_index()` and in `sync_index_projections()` right after its
  `git checkout-index` call, so `check_projections()` and `along git sync` compile the same board.

### Step 3: Green and docs touch
**Files**: tests/test_git_gate_enforcement.py (no new file)
- Step 1 tests pass; add one assertion that `sync_index_projections()` keeps the `External Children:` row for the
  nested-git child in the staged blob (`git cat-file -p :.along/ISSUES.md`).
- No doc change needed beyond the session log: behaviour now matches the documented "projection equals a fresh
  `along issue sync`" rule.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_git_gate_enforcement.py tests/test_projection_autosync.py tests/test_cross_repo_entities.py tests/test_repo_state_gates.py -q`
- Full suite before wrap.

## Requirement -> Step map

- REQ-1 -> Step 1 tests 1 and 2, Step 2 (nested-repo overlay), Step 3.
- REQ-2 -> Step 1 test 3 (and the existing stale-board assertions of the `8a31a508` test), D4.

## Risks & Edge Cases

- A nested repository with uncommitted child changes makes the staged board depend on that repo's working tree; this
  is the same dependency `along issue sync` already has, so the gate and the sync agree.
- Submodules: `git ls-files` lists only the gitlink; the overlay reads the checked-out submodule tree. An
  uninitialized submodule has no `.along/` and contributes nothing, on both sides.
- Cost: one extra `os.walk` (already done by `find_agent_contexts` in the sync itself); negligible next to the
  existing `git checkout-index`.

## Open questions for the operator

- Q1: Should children in nested git repositories appear in the parent's `ISSUES.md` at all, or should
  `find_agent_contexts()` stop at nested repositories (as `find_package_doc_roots()` does)? Default: keep them (they
  are subprojects by the protocol's own rule) and make the gate agree, as planned.
