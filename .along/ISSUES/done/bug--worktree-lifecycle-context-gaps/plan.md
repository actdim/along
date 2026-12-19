# Plan: Worktree mode - affected test attribution, wrap from a worktree, merge-to-wrap guidance

Execution Mode: Role-Based
Order: 12
Depends on: bug--nested-subproject-test-run (Order 11: same functions in `scripts/alongkit/lifecycle.py` (`run_lifecycle_command`) and `scripts/alongkit/gates.py` (`run_test_gate`); land 11 first and rebase this on its resolver)
Touches: scripts/alongkit/lifecycle.py, scripts/alongkit/gates.py, scripts/alongkit/worktree.py, scripts/alongkit/commands/worktree.py, tests/test_worktree.py, tests/test_lifecycle_test_evidence.py, tests/test_verify_policy.py, docs/topic--cli-reference.md, docs/topic--setup-and-workflow.md

## Problem & Root Cause (verified in code)

Line numbers re-verified 2026-12-18 against HEAD 7a9d57ab (before Order 11; after Order 11 find the code by the
quoted text).

1. Affected attribution against the wrong tree (`scripts/alongkit/lifecycle.py` `run_lifecycle_command`, line 209;
   the affected block is lines 260-280):
   `session.resolve_bound(repo_root, bound_key)` (session.py line 904) returns the context holding the binding.
   `session.binding_root()` (session.py line 368) walks up from `<primary>/.along/worktrees/<slug>` past the
   worktree's `.git` FILE to the primary repository (`.git` directory), so `ctx_root` is the primary. Then:
   - `repo.working_tree_changes(ctx_root)` (line 263) lists the PRIMARY working tree: unrelated dirty files of the
     primary leak into `ALONG_ATTRIBUTED_FILES`, and unattributed edits in the worktree are missed.
   - Each path is written as `canonical_relpath(abs_p, ctx_root)` (line 279), i.e. `.along/worktrees/<slug>/...`.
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
   `worktree.close_blockers` (worktree.py line 65; merge-base check lines 84-93) compares `HEAD` with the branch, so right after the merge it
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
`canonical_relpath(..., repo_root)` (gates.py line 202); `execute_wrap` (lines ~1741-1743) switches to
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
- First check in `lifecycle.execute_wrap` (single entry for `along wrap`: `scripts/along_wrap.py` line 120, `commands/session.py` line 330 and
  `closeout.py` line 1069): when `primary_of(repo_root)` is not None, print and return 2:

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
- `execute_wrap` blocker text (lines 1606-1613) loses the generic "Merge it" hint and prints the blocker lines only (they
  now carry the exact next step).

## Steps

### Step 1: `affected_files` and its three call sites
**Files**: `scripts/alongkit/lifecycle.py`, `scripts/alongkit/gates.py`, `tests/test_lifecycle_test_evidence.py`
- Implement `affected_files(repo_root: str, ctx_root: str, slug: Optional[str]) -> List[str]` in lifecycle.py
  directly above `run_lifecycle_command` (line 209). Returns a sorted, de-duplicated list of POSIX paths relative to
  `repo_root`.
- `run_lifecycle_command`: replace lines 260-265 with
  `attributed_files = affected_files(repo_root, ctx_root, bound_slug)` (keep the "falling back to full suite" message),
  and in the writer loop (lines 276-279) write each entry verbatim (`h.write(p + "\n")`). `repo_root` here is the
  directory the command runs in (after Order 11, `along_exec` passes `runner.root` for `enclosing-hook`).
- `execute_wrap` (lines 1742-1744): replace the `attributed` / `wt_changes` / `combined_changes` computation with
  `combined_changes = set(affected_files(repo_root, repo_root, clean_slug))`.
- `run_test_gate` (gates.py; after Order 11 it runs the command in `runner.root`): in the writer loop (line 202
  today), express each path relative to `runner.root` instead of `repo_root`:
  `abs_p = p if os.path.isabs(p) else os.path.join(repo_root, p)`; skip it unless `repo.is_within(abs_p, runner.root)`;
  write `repo.normalize_posix(repo.canonical_relpath(abs_p, runner.root))`. For `source == "hook"` / `"detected"`
  `runner.root == repo_root`, so output is unchanged.
- Tests in `tests/test_lifecycle_test_evidence.py` (new class `TestWorktreeAffectedFiles`; hermetic git fixture via
  `hermetic.make_repo_fixture()` + `git init/commit`, worktree via `worktree.create_worktree(primary, slug)`; session
  attribution via `mock.patch.object(session, "attributed_files", return_value={".along/worktrees/<slug>/src/a.py": {}})`):
  - `test_affected_files_uses_worktree_tree_and_relative_paths`: dirty `primary/README.md`, attributed edit
    `<wt>/src/a.py`, unattributed edit `<wt>/src/b.py` -> `affected_files(wt, primary, slug) == ["src/a.py", "src/b.py"]`.
  - `test_affected_files_primary_session_unchanged`: `affected_files(primary, primary, slug)` equals the old
    `sorted(set(attributed) | set(working_tree_changes(primary)))` for the same fixture.
  - `test_run_lifecycle_command_writes_worktree_relative_list`: fake hook script that copies the file named by
    `ALONG_ATTRIBUTED_FILES` to `<tmp>/captured.txt` and prints `Ran 1 test` / `OK`; call
    `run_lifecycle_command("test", [sys.executable, hook], wt, "passthrough", test_mode="affected")` with
    `session.current_session_key` / `session.resolve_bound` patched to `(primary, slug)` -> captured lines are exactly
    `src/a.py`, `src/b.py`.
  - In `tests/test_verify_policy.py`: `test_gate_attributed_paths_relative_to_runner_root`: resolver patched to
    `TestRunner(<ws root>, [[py, fake_hook]], "enclosing-hook")`, `files=["packages/a/x.py"]` from member
    `<ws root>/packages/a` -> captured line `packages/a/x.py`.

### Step 2: Wrap redirect from inside a worktree
**Files**: `scripts/alongkit/worktree.py`, `scripts/alongkit/lifecycle.py`, `tests/test_worktree.py`
- `primary_of(path: str) -> Optional[str]` in worktree.py directly after `inspect_git_dir` (line 96); the git top is
  found by walking up from `path` to the first directory holding `.git` (dir or file). Returns None when
  `inspect_git_dir(top)["kind"] != "worktree"` or when `top` is not under
  `os.path.join(repo.state_dir(primary), "worktrees")` (compare with `repo.is_within`).
- First statement block of `execute_wrap` (line 1495, before any plan / blocker check): `primary = worktree.primary_of(repo_root)`;
  when not None print the D2 text to stderr (slug = `os.path.basename` of the worktree top) and `return 2`.
- Tests in `tests/test_worktree.py` (new class `TestWrapInsideWorktree`, git fixture as in the existing worktree tests
  of this file):
  - `test_wrap_inside_worktree_redirects`: `execute_wrap(<wt>, slug, dry_run=True)` returns 2; captured stderr contains
    `Wrap must run in the primary repository`, the primary path, `along worktree merge <slug>` and does NOT contain
    `no plan recorded`.
  - `test_primary_of_none_for_primary_plain_and_submodule`: `primary_of(primary) is None`; plain temp repo -> None;
    submodule fixture of `test_14_submodule_not_classified_as_worktree` (line 400) -> None.
  - `test_primary_of_returns_primary_for_along_worktree`: `canonical_path(primary_of(<wt>/src)) == canonical_path(primary)`.

### Step 3: Merge flags, post-merge guidance, staged-squash blocker
**Files**: `scripts/alongkit/commands/worktree.py`, `scripts/alongkit/worktree.py`, `scripts/alongkit/lifecycle.py`, `tests/test_worktree.py`
- `commands/worktree.py` merge branch (lines 133-150): add `parser.add_argument("--ff", action="store_true")` next to
  `--squash` (line 140); `strategy = "ff" if parsed.ff else "squash"` replaces line 144; `--ff` together with
  `--squash` -> `CommandError("along worktree merge: --ff and --squash are mutually exclusive")`. Usage strings at
  lines 68 and 135-136 become `merge  <slug> [--squash|--ff]`. Also add `--ff` to the argparse subparser `p_merge`
  (line 46) so `along worktree --help` lists it. After a successful squash print the D3 next-step line (exact text).
- `worktree.close_blockers` (line 65): inside the merge-base block (lines 84-93), when the existing `diff --quiet HEAD
  <branch>` check fails, run `proc.git(["diff", "--cached", "--quiet", branch, "--", *changed], cwd=repo_root)`; if it
  succeeds append the D3 staged-squash message, else the existing message.
- `execute_wrap` lines 1606-1613: drop the `"\n  Merge it ('along worktree merge <slug>'), commit, or pass
  --force-reason ..."` suffix; replace with `"\n  Or pass --force-reason \"...\"."`.
- Tests in `tests/test_worktree.py` (same fixture style as `test_squash_merged_branch_wrap_succeeds_and_removes_worktree`, line 655):
  - `test_merge_prints_next_step`: run the worktree merge command; stdout contains `are staged, not committed. Next: /along-commit`.
  - `test_merge_ff_fast_forwards`: branch one commit ahead of HEAD, `--ff` -> primary `HEAD` equals branch tip, index clean.
  - `test_close_blockers_staged_squash_message`: after squash, before commit -> exactly one blocker containing
    `are staged but not committed`; none contains `run 'along worktree merge`.
  - `test_close_blockers_staged_squash_with_deletion`: branch deletes a tracked file -> same staged-squash message.
  - Existing `test_squash_merged_branch_wrap_succeeds_and_removes_worktree` passes unchanged.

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

## Commands (in order)
```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_worktree.py tests/test_lifecycle_test_evidence.py tests/test_verify_policy.py tests/test_test_runner.py tests/test_wrap_atomicity.py tests/test_cli_argparse.py -q
along lint scripts/alongkit/lifecycle.py scripts/alongkit/gates.py scripts/alongkit/worktree.py scripts/alongkit/commands/worktree.py docs/topic--cli-reference.md docs/topic--setup-and-workflow.md
along sanitize --check
```
Expected: tests exit 0 with non-zero counts; lint clean; `along sanitize --check` reports no findings (ticket AC).

## Definition of done
- [x] AC "`along test --affected` inside a worktree writes worktree-relative `ALONG_ATTRIBUTED_FILES` paths from the
      worktree's working tree and session attribution": `affected_files` + Step 1 tests green.
- [x] AC "`along wrap` invoked inside a worktree ... redirects to the primary repository without a false missing-plan
      error": `test_wrap_inside_worktree_redirects` green.
- [x] AC "Hermetic tests cover worktree `ALONG_ATTRIBUTED_FILES` path resolution and `along wrap` worktree context
      handling": `TestWorktreeAffectedFiles`, `TestWrapInsideWorktree` in temp git fixtures only.
- [x] AC "Passes `along sanitize --check` and full test suite": commands above; full suite once by operator/CI.
- [x] REQ-3: `--ff` flag, next-step line after squash, staged-squash blocker text; docs updated (Step 4).

## Decisions taken
- Ticket Q1: `along wrap` inside a worktree fails fast with the redirect (D2), no auto-resolve; applies to `--dry-run`;
  `--force-reason` does not bypass it. (default, operator may override)
- Ticket Q2: squash-staging stays the default with explicit guidance and an accurate blocker (D3); `--ff` added; no
  `--commit` option (it would bypass `/along-commit`). (default, operator may override)
- `.along/scripts/test.py` `_worktree_rel_prefix` stays as a defence for older engines. (default, operator may override)

## Do not
- Do not change `.along/scripts/test.py` or `tests/test_test_runner.py` assertions.
- Do not make wrap auto-commit the squash or auto-resolve the primary context.
- Do not re-derive Order 11's resolver; use `TestRunner.root` as delivered by Order 11.
- Do not run tests against this repository's real `.along/worktrees/`; fixtures live in temp dirs.
- Do not edit existing assertions in `tests/test_worktree.py` to make them pass.
