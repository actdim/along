# Plan: staged projection_protection sees the same subproject children as `along issue sync`

Execution Mode: Direct (4 files; Steps 1-3 and Step 4 are independent and can be committed separately)
Order: 4
Depends on: none (touches no hook module; independent of Orders 2, 3, 5, 6)
Touches: scripts/alongkit/gitgates.py, tests/test_git_gate_enforcement.py, scripts/along_commit.py, tests/test_commit.py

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
**Files**: tests/test_git_gate_enforcement.py (class `TestGitHooksEndToEnd`, line 131; its `setUp` builds a temp
git repo with `feat--a` and a synced board; helpers `_gg_git` (line 53), `_gg_write` (line 58), `_gg_issue`
(line 44); add the tests next to `test_projection_protection_includes_nested_subproject_external_children`, line 291)
- `test_staged_sync_output_with_children_passes` (ticket shape, same repo): child `feat--child` with `parent: feat--a`
  in `sub/.along/ISSUES/` tracked by the root repo; `entities.sync_issues_board(<root>/sub)` then
  `entities.sync_issues_board(self.repo)`; `git add -A`; assert `gitgates.check_pre_commit(self.repo) == []` and the
  staged `ISSUES.md` contains `External Children:`. Expected green on HEAD; pins the regression of `8a31a508` under
  this ticket's name (REQ-1).
- `test_staged_sync_output_with_nested_git_children_passes`: same, but `sub/` is its own repository
  (`_gg_git(sub, "init", "-q", "-b", "main")`, same user config as `setUp`) and the root `.gitignore` contains
  `sub/`; stage only the root changes (`git add -A` in `self.repo`); assert `gitgates.check_pre_commit(self.repo) ==
  []`. Expected red on HEAD (violation `projection_protection` on `.along/ISSUES.md`).
- `test_staged_hand_edit_still_rejected`: append `- hand edit\n` to `.along/ISSUES.md`, `git add .along/ISSUES.md`;
  assert at least one violation with `gate == "projection_protection"` (REQ-2).
- All three use only the `setUp` temp repo (`tempfile.mkdtemp(prefix="along-gitgates-")`), never this repository.

### Step 2: Nested-repo contexts in index snapshots
**Files**: scripts/alongkit/gitgates.py
- New helper after `_is_along_under_roots()` (line 217):
  `_nested_repo_contexts(repo_root: str, roots: Sequence[str]) -> List[str]`: for each staged root, call
  `repo.find_agent_contexts(os.path.join(repo_root, root))` (`repo.py` line 667); keep a context when it, or any
  directory between the staged root and it, contains a `.git` entry (`os.path.exists(os.path.join(d, ".git"))`,
  walking up and stopping at `repo_root`, exclusive); return POSIX paths relative to `repo_root`, sorted, unique.
- New helper `_overlay_nested_issue_trees(repo_root: str, roots: Sequence[str], dest: str) -> None`: for each
  context from `_nested_repo_contexts`, `src = <repo_root>/<ctx>/.along/ISSUES`; when `src` is a directory and
  `<dest>/<ctx>/.along` does not exist, `shutil.copytree(src, <dest>/<ctx>/.along/ISSUES,
  ignore=_SNAPSHOT_IGNORE)` (only `ISSUES/`, D3; `_SNAPSHOT_IGNORE` is defined at line 203 and already used by
  `_snapshot_from_tree()`, line 341; do not add a new ignore list).
- Call `_overlay_nested_issue_trees(repo_root, roots, dest)` as the last statement of `_snapshot_from_index()`
  (lines 231-240), and in `sync_index_projections()` (line 243) right after the `git checkout-index` call (~line 266)
  with `dest=tmp`, so `check_projections()` and `along git sync` compile the same board.

### Step 3: Green and docs touch
**Files**: tests/test_git_gate_enforcement.py (no new file)
- Step 1 tests pass; add one assertion that `sync_index_projections()` keeps the `External Children:` row for the
  nested-git child in the staged blob (`git cat-file -p :.along/ISSUES.md`).
- No doc change needed beyond the session log: behaviour now matches the documented "projection equals a fresh
  `along issue sync`" rule.

### Step 4: `along commit` report order and index restore on abort (REQ-3, REQ-4; added 2026-12-18)
**Files**: scripts/along_commit.py, tests/test_commit.py
Verified in code (`scripts/along_commit.py`):
- `main()` (~125) prints progress with `print()` to stdout; gate reports go to stderr (~276-279, ~289-291) and
  `_abort()` (~46) prints to stderr and exits 1 without touching the index.
- `--paths` staging is `git add -- <paths>` (~217); `--all` is `git add -A` (~211); then `git diff --cached`
  (~223) collects EVERYTHING staged, and `git commit -m` (~300) commits all of it. `sync_index_projections()`
  (~241) also writes regenerated projections into the index.
Changes (all in `scripts/along_commit.py`):
- Output order (REQ-3):
  - First statement of `main()` (line 125): `if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)`.
  - `_abort()` (line 46) calls `sys.stdout.flush()` before its `print(..., file=sys.stderr)`.
  - Add `sys.stdout.flush()` immediately before each stderr report block: the stub report (line 276) and the
    `gitgates.format_report` print (line 290). With line buffering this is belt and braces; keep both.
- Index snapshot (REQ-4):
  - Module-level `_INDEX_SNAPSHOT: Optional[str] = None` and helper
    `_restore_index(repo_root: str) -> None`: when `_INDEX_SNAPSHOT` is set, run
    `proc.git(["read-tree", _INDEX_SNAPSHOT], cwd=repo_root)`; on failure print to stderr
    `[Warning] Could not restore the index; restore it with: git read-tree <tree>` (tree id filled in). Never raises.
  - Helper `_exit_restoring(repo_root: str, code: int) -> NoReturn`: `sys.stdout.flush()`, `_restore_index()`,
    `sys.exit(code)`.
  - Right before the `# 4. Stage changes` block (line 208): `snap = proc.git(["write-tree"], cwd=repo_root)`; when
    `snap.ok`, set `_INDEX_SNAPSHOT = snap.out.strip()`; otherwise (unmerged entries) print
    `[Notice] The index has unmerged entries; it will not be restored if this commit aborts.` and leave it None.
  - `_abort()` calls `_restore_index(repo_root)` after `bypass.record_failure(...)` and before printing. Aborts that
    happen before the snapshot (lines 145-176) find `_INDEX_SNAPSHOT is None` and change nothing.
  - Replace the failure exits after staging with `_exit_restoring(repo_root, ...)`: staging failures (lines 214 and
    220, code 1), "No staged changes" (line 228, code 1), git commit failure (line 306, `res.returncode`). The
    `sys.exit(0)` exits (line 250 "Nothing left to commit", line 304 "nothing to commit") stay as they are.
  - Clear the snapshot (`_INDEX_SNAPSHOT = None`) after a successful `git commit` (line 307), so a later push failure
    (line 323) does not rewrite the index.
- Foreign staged files (REQ-4): in the `elif parsed.paths:` branch (line 215), after a successful `git add`:
  `all_staged = set(git diff --cached --name-only)`, `named = set(git diff --cached --name-only -- <parsed.paths>)`,
  `foreign = sorted(all_staged - named)`. This runs before `sync_index_projections()` (line 241), so regenerated
  projections are never counted as foreign. When `foreign` is non-empty: `_abort(repo_root, "Commit aborted: files
  staged before this call are outside --paths: <comma-separated list>. Unstage them or include them in --paths.")`.
  Runs with and without `-n` (it is a binding check, like the projection sync). No change for `--all` or for a call
  without `--paths` (it commits the index as today).

Tests (`tests/test_commit.py`, class `TestAlongCommitStaging`, line 211; fixture `repo_fixture()` from
`tests/hermetic.py` plus the class helper `_init_git_repo(root)`; never this repository):
- `test_15_abort_report_is_last_block_when_piped` (REQ-3): stage an issue file whose front matter has
  `blocked_by: [feat--missing]` (no such issue: entity reference violation from `gitgates.check_pre_commit`, the
  incident shape); run `[sys.executable, <repo>/scripts/along_commit.py, "fix: x", "-i", <slug>, "--paths",
  <issue path>]` with `subprocess.run(cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
  env=<os.environ copy with ALONG_HOME set to a temp dir>)`; assert exit code 1, the last non-empty output line is
  `Commit aborted due to pre-commit quality gate violations.`, and every line starting with `->` comes before the
  first line of the gate report.
- `test_16_abort_restores_index` (REQ-4): stage `pre.txt` with `git add` (user staging), run an aborting
  `along_commit.main(["fix: x", "-i", <slug>, "--paths", <the issue file of test 15>])` in-process (same violation as test 15, `os.chdir(root)` as
  the existing tests do, `assertRaises(SystemExit)`); assert `git diff --cached --name-only` equals the list taken
  before the call (`["pre.txt"]`), and `git log -1 --format=%s` is unchanged.
- `test_17_paths_refuses_foreign_staged_file` (REQ-4): `git add a.txt`; `along_commit.main(["test b", "--paths",
  "b.txt", "-n", "--reason", "fixture"])` -> SystemExit 1, captured stderr contains `a.txt` and `--paths`;
  HEAD unchanged; `git diff --cached --name-only` == `["a.txt"]`.
- `test_18_paths_commit_contains_only_named_and_projection` (REQ-4): with a clean index, `--paths b.txt` commits;
  `git show --name-only --format= HEAD` == `["b.txt"]` (plus `.along/ISSUES.md` only when the fixture has a board
  that the sync regenerates).
- Existing `test_11_paths_stages_designated_files` and `test_12_nothing_staged_aborts_with_error` stay unchanged and
  must pass.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_git_gate_enforcement.py tests/test_projection_autosync.py tests/test_cross_repo_entities.py tests/test_repo_state_gates.py tests/test_commit.py -q`
- Full suite before wrap.

## Commands (in order)

```bash
# 1. Step 1 only: nested-git test red, the other two green
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_git_gate_enforcement.py -q
# 2. After Steps 2-3: all green
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_git_gate_enforcement.py tests/test_projection_autosync.py tests/test_cross_repo_entities.py tests/test_repo_state_gates.py -q
# 3. After Step 4: all green
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_commit.py tests/test_parallel_closeout.py tests/test_wrap_engine_writes.py -q
# 4. Lint and typography on the changed files: no findings
along lint scripts/alongkit/gitgates.py scripts/along_commit.py tests/test_git_gate_enforcement.py tests/test_commit.py
along sanitize
# 5. Full suite before wrap: green
python .along/scripts/test.py -q
```

If step 1 shows the nested-git test green on HEAD as well, stop after Step 1 (D1) and go straight to Step 4.

## Definition of done

- [x] Test `test_staged_sync_output_with_children_passes` and `test_staged_sync_output_with_nested_git_children_passes`
      green (acceptance 1: valid `along issue sync` output passes in staged mode).
- [x] Test `test_staged_hand_edit_still_rejected` green (acceptance 2).
- [x] Test `test_15_abort_report_is_last_block_when_piped` green (acceptance 3).
- [x] Tests `test_16_abort_restores_index`, `test_17_paths_refuses_foreign_staged_file`,
      `test_18_paths_commit_contains_only_named_and_projection` green (acceptance 4).
- [x] Targeted Commands 2-3 green; `along lint` and `along sanitize` clean; full suite executed by `along wrap` gate (acceptance 5).

## Requirement -> Step map

- REQ-1 -> Step 1 tests 1 and 2, Step 2 (nested-repo overlay), Step 3.
- REQ-2 -> Step 1 test 3 (and the existing stale-board assertions of the `8a31a508` test), D4.
- REQ-3 -> Step 4 (line-buffered stdout, flush before stderr reports; test a).
- REQ-4 -> Step 4 (index snapshot and restore on abort, foreign staged files refused with `--paths`; tests b-d).

## Risks & Edge Cases

- A nested repository with uncommitted child changes makes the staged board depend on that repo's working tree; this
  is the same dependency `along issue sync` already has, so the gate and the sync agree.
- Submodules: `git ls-files` lists only the gitlink; the overlay reads the checked-out submodule tree. An
  uninitialized submodule has no `.along/` and contributes nothing, on both sides.
- Cost: one extra `os.walk` (already done by `find_agent_contexts` in the sync itself); negligible next to the
  existing `git checkout-index`.

- Callers that pass `--paths`: `closeout.stage_own_history()` (`closeout.py` ~line 912) pre-stages a filtered
  `.along/HISTORY.md` index blob via `git update-index --cacheinfo` before `closeout._commit()` (`closeout.py`
  ~line 1173) and `lifecycle.py` (`~line 1129`). Caught by `test_parallel_closeout.py::test_closeout_leaves_foreign_protocol_and_history_lines`.
  Fixed by passing an internal `ALONG_COMMIT_KEEP_STAGED` JSON env var (mirroring `ALONG_CLOSEOUT_DEFER_PROJECTIONS`)
  from `closeout.py` and `lifecycle.py` so only that explicitly pre-staged filtered blob is exempt while direct
  `along commit --paths` still rejects foreign staged files.

## Decisions taken

- Children in nested git repositories stay in the parent's `ISSUES.md` (they are subprojects by the protocol's own
  rule); the gate is made to agree, as planned (default, operator may override).
- The foreign-staged-files check runs also under `-n --reason` (it protects commit-issue binding, not quality)
  (default, operator may override).
- Owner of the `along commit` defects (report order, index restore on abort) is this ticket (operator decision
  2026-12-18).

## Do not

- Do not change `repo.find_agent_contexts()` or `entities/projections.py` (Order 1 owns `projections.py`).
- Do not touch hook modules (`scripts/alongkit/hooks/**`): Orders 2, 3, 5, 6 own them.
- Do not hand-edit `.along/ISSUES.md` or any other projection; run `along issue sync`.
- Do not edit existing tests in `tests/test_commit.py` or `tests/test_git_gate_enforcement.py` to make them pass;
  only add the tests named above.
- Do not change behavior of `--all` or of a call without `--paths` beyond restore-on-abort and output order.
- Do not run tests against this repository's `.along/` or the real `~/.along`; temp repos and temp `ALONG_HOME` only.
