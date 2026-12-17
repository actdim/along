# Plan: Worktree mode - affected test attribution, wrap from a worktree, merge-to-wrap guidance

Execution Mode: Role-Based
Order: 12
Depends on: bug--nested-subproject-test-run (Order 11: same functions in `scripts/alongkit/lifecycle.py` (`run_lifecycle_command`) and `scripts/alongkit/gates.py` (`run_test_gate`); land 11 first and rebase this on its resolver)
Touches: scripts/alongkit/lifecycle.py, scripts/alongkit/gates.py, scripts/alongkit/worktree.py, scripts/alongkit/commands/worktree.py, tests/test_worktree.py, tests/test_lifecycle_test_evidence.py, docs/topic--cli-reference.md, docs/topic--setup-and-workflow.md

## Problem & Root Cause (verified in code)

1. Affected attribution against the wrong tree (`scripts/alongkit/lifecycle.py` `run_lifecycle_command`, lines ~230-283):
   `session.resolve_bound(repo_root, bound_key)` (session.py line 904) returns the context holding the binding.
   `session.binding_root()` (session.py line 368) walks up from `<primary>/.along/worktrees/<slug>` past the
   worktree's `.git` FILE to the primary repository (`.git` directory), so `ctx_root` is the primary. Then:
   - `repo.working_tree_changes(ctx_root)` (line ~258) lists the PRIMARY working tree: unrelated dirty files of the
     primary leak into `ALONG_ATTRIBUTED_FILES`, and unattributed edits in the worktree are missed.
   - Each path is written as `canonical_relpath(abs_p, ctx_root)` (line ~275), i.e. `.along/worktrees/<slug>/...`.
   Status of the ticket text: the "no worktree-prefix stripping in the repo hook" part is STALE. `.along/scripts/test.py`
   already strips the prefix (`_worktree_rel_prefix` / `_normalize_rel_path`, lines 161-178, used by
   `_resolve_affected_tests` line ~409; covered by `tests/test_test_runner.py`
   `test_worktree_prefixed_attributed_paths_strip_active_worktree`, line 315). But only this repository's hook does
   that; any other repository's hook receives primary-relative paths, and the primary's dirty files still leak.
   The fix belongs at the source (the engine), not in every hook.
2. `along wrap` inside a worktree (`scripts/along_wrap.py` line 117 `repo.find_repo_root()` -> worktree dir, because
   the worktree checks out a tracked `.along/`). `lifecycle.execute_wrap` (line 1495) then checks
   `session.plan_recorded(repo_root, slug)` (line ~1593) against the worktree's `.along/ISSUES/<key>/plan.md`, while
   `along plan draft` wrote it in the primary -> false `[Error] Wrap aborted: no plan recorded`. Even with the plan
   found, tests, commit and `worktree.close_blockers` (line ~1606) would all run against the wrong tree.
3. Merge-to-wrap friction (`scripts/alongkit/commands/worktree.py` line 144):
   `strategy = "squash" if parsed.squash or len(sub_args) == 1 else "ff"`. Any extra argument other than `--squash`
   is rejected by `check_unknown_args` (line ~142), so `"ff"` is unreachable: the command ALWAYS squashes, and
   `worktree.merge_worktree` (worktree.py line 575) runs `git merge --squash`, which stages without committing.
   `worktree.close_blockers` (worktree.py lines 84-93) compares `HEAD` with the branch, so right after the merge it
   reports `branch 'along/<slug>' has changes not in HEAD (run 'along worktree merge <slug>' and commit)`, telling the
   user to repeat the merge they just did.

## Design / Decisions

### D1. Attributed files are computed relative to the tree that runs the tests (REQ-1)

New `lifecycle.affected_files(repo_root: str, ctx_root: str, slug: Optional[str]) -> List[str]`:
- session attribution `session.attributed_files(ctx_root, slug)` keys are relative to `ctx_root`; each becomes
  absolute, is kept only if `repo.is_within(abs, repo_root)`, and is re-expressed as
  `normalize_posix(canonical_relpath(abs, repo_root))`. Attribution of files outside the worktree (primary-only files)
  is dropped: they are not in the tree under test.
- working-tree changes come from `repo.working_tree_changes(repo_root)` (the worktree itself), never from `ctx_root`.
- Same output when `repo_root == ctx_root` (primary sessions): no behaviour change outside worktrees.

`run_lifecycle_command` writes the list verbatim (already `repo_root`-relative). `gates.run_test_gate` already writes
`canonical_relpath(..., repo_root)` (gates.py line ~232); `execute_wrap` (lines ~1741-1743) switches to
`affected_files(repo_root, repo_root, clean_slug)` so wrap and `along test` share one function. After Order 11 the
command may run in an enclosing context (`TestRunner.root`); the file list is then expressed relative to that root
with the same function (`affected_files(runner.root, ctx_root, slug)`).

`.along/scripts/test.py` keeps `_worktree_rel_prefix` as a defence for older engines; no change there.

### D2. `along wrap` inside a worktree fails fast with a redirect (REQ-2, ticket Q1)

Decision proposed: fail fast, do not auto-resolve. Auto-resolving to the primary would run the test gate, the
commit and `close_blockers` on the primary, where the worktree work is not merged yet; the wrap would test the wrong
tree or block anyway. A redirect is honest and cheap.

- New `worktree.primary_of(path: str) -> Optional[str]`: returns `inspect_git_dir(git_top).primary_repo` when `path`
  is inside an Along worktree (`inspect_git_dir(...)["kind"] == "worktree"` and the worktree directory sits under
  `<primary>/.along/worktrees/`), else None. Reuses `inspect_git_dir` (worktree.py line 96), no new git parsing.
- First check in `lifecycle.execute_wrap` (single entry for `along wrap`, `commands/session.py` line ~330 and
  `closeout.py` line ~1069): when `primary_of(repo_root)` is not None, print and return 2:

```text
[Error] Wrap must run in the primary repository, not inside the worktree of '<slug>'.
  Primary repository: <primary path>
  From there: along worktree merge <slug>  ->  /along-commit (refs #<slug>)  ->  along wrap <slug>
```

  Applies to `--dry-run` too (the dry run would report the same false missing plan). `--force-reason` does not
  bypass it: there is nothing to force, the user just runs the command elsewhere.

### D3. Merge guidance and an accurate blocker (REQ-3, ticket Q2)

Decision proposed: keep squash-staging as the default (one commit per issue on the primary branch, written by
`/along-commit` so commit-issue-binding, typography and test gates apply), and make every message say so.
- `commands/worktree.py`: replace the unreachable heuristic with explicit flags: default squash; `--ff` for a
  fast-forward (`merge_worktree(..., strategy="ff")`, already implemented); `--squash` kept as a no-op alias. Usage
  text (lines ~68, ~135) updated. After a successful squash, print:
  `-> Changes of 'along/<slug>' are staged, not committed. Next: /along-commit (refs #<slug>), then 'along wrap <slug>'.`
- `worktree.close_blockers` (lines 84-93): when the branch differs from `HEAD` but the INDEX already matches the
  branch for the changed paths (`git diff --cached --quiet <branch> -- <changed>` succeeds), report
  `squash-merged changes of 'along/<slug>' are staged but not committed: commit them (/along-commit), then wrap`
  instead of asking to merge again. Still a blocker: wrap's auto-commit (`_auto_commit_wrapped_work`, line 983)
  commits attributed paths, and the worktree's attribution keys (`.along/worktrees/<slug>/...`) do not name the
  primary paths, so it cannot safely take over the squash commit.
- `execute_wrap` blocker text (line ~1610) loses the generic "Merge it" hint and prints the blocker lines only (they
  now carry the exact next step).

## Steps

### Step 1: `affected_files` and its three call sites
**Files**: `scripts/alongkit/lifecycle.py`, `scripts/alongkit/gates.py`, `tests/test_lifecycle_test_evidence.py`
- Implement D1; use it in `run_lifecycle_command` (replacing lines ~256-259 and the relpath loop ~272-276) and in
  `execute_wrap` (lines ~1741-1743); `run_test_gate` keeps receiving `files` but they are already `repo_root`-relative.
- Tests (hermetic git fixture + `worktree.create_worktree`): with a dirty unrelated file in the primary and an
  unattributed edit plus an attributed edit in the worktree, the file passed via `ALONG_ATTRIBUTED_FILES` contains
  exactly the two worktree paths, worktree-relative (capture by running a tiny fake hook that copies the file).

### Step 2: Wrap redirect from inside a worktree
**Files**: `scripts/alongkit/worktree.py`, `scripts/alongkit/lifecycle.py`, `tests/test_worktree.py`
- `primary_of` + the first check in `execute_wrap` (D2).
- Tests: `execute_wrap(<worktree path>, slug, dry_run=True)` returns 2, prints the primary path and the three steps,
  and does not print "no plan recorded"; `primary_of` is None for the primary, for a submodule (reuse the fixture of
  `test_14_submodule_not_classified_as_worktree`, line 400) and for a plain repo.

### Step 3: Merge flags, post-merge guidance, staged-squash blocker
**Files**: `scripts/alongkit/commands/worktree.py`, `scripts/alongkit/worktree.py`, `scripts/alongkit/lifecycle.py`, `tests/test_worktree.py`
- D3 changes.
- Tests: `along worktree merge <slug>` output contains the next-step line; `--ff` fast-forwards a branch ahead of
  HEAD; after squash and before commit, `close_blockers` returns the staged-squash message (not the "run merge"
  message); after commit it returns [] (existing `test_squash_merged_branch_wrap_succeeds_and_removes_worktree`,
  line 655, keeps passing unchanged).

### Step 4: Docs
**Files**: `docs/topic--cli-reference.md`, `docs/topic--setup-and-workflow.md`
- `along worktree merge` flags and the merge -> commit -> wrap sequence; wrap must run in the primary repository.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_worktree.py tests/test_lifecycle_test_evidence.py tests/test_test_runner.py tests/test_wrap_atomicity.py tests/test_cli_argparse.py -q`
- Manual (operator): `along start <slug> --worktree`, edit a file in the worktree, `along test --affected` prints
  `-> [affected] Running N test file(s)` (no full-suite fallback); `along wrap <slug> --dry-run` inside the worktree
  prints the redirect; merge, `/along-commit`, wrap from the primary succeeds.

## Requirement -> Step map
- REQ-1 (affected mode collects worktree changes and writes worktree-relative paths) -> Step 1.
- REQ-2 (wrap inside a worktree resolves or blocks with an explicit redirect, no false missing-plan error) -> Step 2.
- REQ-3 (explicit squash-then-commit guidance, no misleading intermediate blocker) -> Step 3, Step 4.

## Risks & Edge Cases
- Tools that relied on `ALONG_ATTRIBUTED_FILES` containing `.along/worktrees/<slug>/` prefixes: only this repo's
  `test.py` reads them, and its stripping is a no-op for already-relative paths.
- A worktree created outside `.along/worktrees/` (plain `git worktree add`): `primary_of` returns None (not an Along
  worktree), so wrap behaves as today; D1 still uses `repo_root`'s own working tree, which is correct for any worktree.
- `git diff --cached --quiet <branch> -- <paths>` with deleted files: pass the changed path list from the existing
  `merge-base` diff (worktree.py line ~86), which includes deletions; covered by a deletion case in Step 3 tests.
- Overlap with Order 11 in `run_lifecycle_command` and `run_test_gate`: implement after Order 11 and use its
  `TestRunner.root` as the base for D1 paths.

## Open questions for the operator
- Q1 (ticket Q1): wrap from inside a worktree - proposed default: fail fast with the redirect (D2), no auto-resolve.
- Q2 (ticket Q2): merge default - proposed default: keep squash-staging plus explicit guidance and an accurate
  blocker (D3); add `--ff`. A `--commit` option that commits the squash itself is left out (it would bypass
  `/along-commit`); file a follow-up only if the extra step still hurts.
