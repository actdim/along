---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: worktree-lifecycle-context-gaps
agent: antigravity
branch: main
commit: 14d439de
summary: Fix worktree affected file attribution, wrap redirect, and merge-to-wrap flow
issues_advanced: []
issues_completed: [bug--worktree-lifecycle-context-gaps]
decisions: []
files: [.along/ISSUES/bug--worktree-lifecycle-context-gaps.md, .along/ISSUES/bug--worktree-lifecycle-context-gaps/plan.md, docs/topic--cli-reference.md, docs/topic--setup-and-workflow.md, scripts/alongkit/commands/worktree.py, scripts/alongkit/gates.py, scripts/alongkit/lifecycle.py, scripts/alongkit/worktree.py, tests/test_lifecycle_test_evidence.py, tests/test_verify_policy.py, tests/test_worktree.py]
---

# Session: Worktree lifecycle context gaps

## Summary
Fix worktree affected file attribution, wrap redirect, and merge-to-wrap flow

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

#### Execution Trace: worktree-lifecycle-context-gaps
- 2026-12-19T00:44:49Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-19T00:45:59Z step 1: pending -> in-progress
- 2026-12-19T00:46:21Z edit scripts/alongkit/lifecycle.py
- 2026-12-19T00:46:22Z edit scripts/alongkit/gates.py
- 2026-12-19T00:46:23Z edit tests/test_lifecycle_test_evidence.py
- 2026-12-19T00:46:24Z edit tests/test_verify_policy.py
- 2026-12-19T00:47:29Z edit scripts/alongkit/gates.py
- 2026-12-19T00:47:39Z edit tests/test_verify_policy.py (x2)
- 2026-12-19T00:49:29Z step 1: in-progress -> passed
- 2026-12-19T00:49:33Z step 2: pending -> in-progress
- 2026-12-19T00:49:42Z edit scripts/alongkit/worktree.py
- 2026-12-19T00:49:43Z edit scripts/alongkit/lifecycle.py
- 2026-12-19T00:49:44Z edit tests/test_worktree.py
- 2026-12-19T00:50:21Z step 2: in-progress -> passed
- 2026-12-19T00:50:26Z step 3: pending -> in-progress
- 2026-12-19T00:50:40Z edit scripts/alongkit/commands/worktree.py
- 2026-12-19T00:50:41Z edit scripts/alongkit/worktree.py
- 2026-12-19T00:50:42Z edit scripts/alongkit/lifecycle.py
- 2026-12-19T00:50:43Z edit tests/test_worktree.py
- 2026-12-19T00:51:44Z step 3: in-progress -> passed
- 2026-12-19T00:51:48Z step 4: pending -> in-progress
- 2026-12-19T00:52:03Z edit docs/topic--cli-reference.md
- 2026-12-19T00:52:04Z edit docs/topic--setup-and-workflow.md
- 2026-12-19T00:52:37Z step 4: in-progress -> passed
- 2026-12-19T00:52:45Z edit .along/ISSUES/bug--worktree-lifecycle-context-gaps.md
- 2026-12-19T00:52:46Z edit .along/ISSUES/bug--worktree-lifecycle-context-gaps/plan.md
- 2026-12-19T00:56:02Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: `affected_files` and its three call sites

VERDICT: PASS

##### Findings & Verification
- Added `lifecycle.affected_files(repo_root, ctx_root, slug)` in `scripts/alongkit/lifecycle.py`: resolves session attribution keys relative to `ctx_root`, drops entries outside `repo_root`, unions with `repo.working_tree_changes(repo_root)`, and returns sorted de-duplicated POSIX paths relative to `repo_root`.
- Updated `run_lifecycle_command` to call `affected_files(repo_root, ctx_root, bound_slug)` and write each path verbatim to `ALONG_ATTRIBUTED_FILES`.
- Updated `execute_wrap` to compute `combined_changes = set(affected_files(repo_root, repo_root, clean_slug))`.
- Updated `gates.run_test_gate` in `scripts/alongkit/gates.py` to express paths relative to `runner.root`, skipping paths outside `runner.root`.
  - Deviation/fix noted: when `runner.root != repo_root` (e.g. `enclosing-hook` for a workspace member `packages/a`) and a relative path in `files` is already `runner.root`-relative (e.g. `packages/a/x.py`, as `git status` emits and as Step 1's test specifies), naively joining with `repo_root` produces `packages/a/packages/a/x.py`. Added a narrow `rel_prefix` resolution fallback (`not os.path.exists(cand_repo)` and `(norm_p.startswith(rel_prefix + "/") or os.path.exists(cand_runner))`) so both `repo_root`-relative (`x.py`) and `runner.root`-relative (`packages/a/x.py`) entries map to `packages/a/x.py`.
  - Pre-existing observation (out of scope): `affected_files` still calls `repo.working_tree_changes(repo_root)`, which uses `git status` (git-top-relative); for worktrees and `enclosing-hook` runs `repo_root` is the git top, so paths are already accurate. Only `execute_wrap` on a non-git nested subproject would differ.
- Added `TestWorktreeAffectedFiles` in `tests/test_lifecycle_test_evidence.py` and `test_gate_attributed_paths_relative_to_runner_root` in `tests/test_verify_policy.py` using `hermetic.make_repo_fixture(..., test=self)` and `hermetic.temp_dir(self, ...)` (no `shutil.rmtree(..., ignore_errors=True)`).
  - Note: repo-level `.along/config.yaml` only accepts `required` or `none`, so `test_gate_attributed_paths_relative_to_runner_root` records an issue-level `affected` approval event on `debt--member-task`.
- Targeted tests: `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_lifecycle_test_evidence.py tests/test_verify_policy.py -q` -> `Ran 54 tests in 17.401s`, `OK`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [54/54 in test_lifecycle_test_evidence.py, test_verify_policy.py]
- Diff Scope Audit: EXECUTED (PASS) [lifecycle.py, gates.py, test_lifecycle_test_evidence.py, test_verify_policy.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [static search via Select-String on run_test_gate and working_tree_changes]
- Documentation Parity: SKIPPED (pending Step 4)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-2

#### Step 2 Review: Wrap redirect from inside a worktree

VERDICT: PASS

##### Findings & Verification
- Added `_find_git_top(path)` and `primary_of(path)` in `scripts/alongkit/worktree.py` directly after `inspect_git_dir`. Walks up to the nearest directory containing `.git`, requires `inspect_git_dir(top)["kind"] == "worktree"` and `top` strictly under `<primary>/.along/worktrees/`, and returns `repo.canonical_path(primary)` (else `None`).
- Added early worktree check at the start of `lifecycle.execute_wrap` (before issue lookup, plan checks, and blocker checks; applies to `--dry-run` and is not bypassed by `--force-reason`). Prints the D2 redirect message to stderr with the worktree basename slug and returns `2`.
- Added `TestWrapInsideWorktree` in `tests/test_worktree.py` using `hermetic.make_repo_fixture(..., test=self)` (no `shutil.rmtree(..., ignore_errors=True)`):
  - `test_wrap_inside_worktree_redirects`
  - `test_primary_of_none_for_primary_plain_and_submodule`
  - `test_primary_of_returns_primary_for_along_worktree`
- Targeted tests: `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_worktree.py -q` -> `Ran 30 tests in 23.984s`, `OK`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [30/30 in test_worktree.py]
- Diff Scope Audit: EXECUTED (PASS) [worktree.py, lifecycle.py, test_worktree.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [static check on execute_wrap callers via plan analysis]
- Documentation Parity: SKIPPED (pending Step 4)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-3

#### Step 3 Review: Merge flags, post-merge guidance, staged-squash blocker

VERDICT: PASS

##### Findings & Verification
- Updated `scripts/alongkit/commands/worktree.py`:
  - Added `--ff` flag to `p_merge` subparser and `merge` command parser.
  - Updated usage strings to `merge  <slug> [--squash|--ff]` / `merge <slug> [--squash|--ff]`.
  - Rejected `--ff` and `--squash` together with `CommandError("along worktree merge: --ff and --squash are mutually exclusive")`.
  - Replaced unreachable heuristic with `strategy = "ff" if parsed.ff else "squash"`.
  - Printed the D3 next-step message after a successful squash merge.
- Updated `worktree.close_blockers` in `scripts/alongkit/worktree.py` to check `git diff --cached --quiet <branch> -- <changed>` when `HEAD` differs from `branch`, reporting `"squash-merged changes of 'along/<slug>' are staged but not committed: commit them (/along-commit), then wrap"` instead of instructing to merge again.
- Updated `lifecycle.execute_wrap` blocker footer to drop the redundant `"Merge it ('along worktree merge <slug>'), commit,"` suffix (leaving `Or pass --force-reason "...".`).
- Added Step 3 tests to `TestWorktreeLifecycleHardening` in `tests/test_worktree.py` (no existing assertions modified; no `shutil.rmtree(..., ignore_errors=True)`):
  - `test_merge_prints_next_step`
  - `test_merge_ff_fast_forwards`
  - `test_merge_ff_and_squash_mutually_exclusive`
  - `test_close_blockers_staged_squash_message`
  - `test_close_blockers_staged_squash_with_deletion`
- Existing `test_squash_merged_branch_wrap_succeeds_and_removes_worktree` passed unchanged.
- Targeted tests: `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_worktree.py tests/test_wrap_atomicity.py tests/test_cli_argparse.py tests/test_test_runner.py -q` -> `Ran 79 tests in 48.954s`, `OK`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [79/79 in test_worktree.py, test_wrap_atomicity.py, test_cli_argparse.py, test_test_runner.py]
- Diff Scope Audit: EXECUTED (PASS) [commands/worktree.py, worktree.py, lifecycle.py, test_worktree.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: DEGRADED (PASS) [static search via Select-String on close_blockers, merge_worktree, worktree merge]
- Documentation Parity: SKIPPED (pending Step 4)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-4

#### Step 4 Review: Docs

VERDICT: PASS

##### Findings & Verification
- Updated `docs/topic--cli-reference.md`:
  - `along worktree merge <slug> [--squash|--ff]` documentation (default squash-staging, `--squash` no-op alias, `--ff` fast-forward, mutually exclusive).
  - Merge-to-wrap sequence running from the primary repository.
  - Worktree guard note under `along wrap` (exit 2 redirect including `--dry-run`, not bypassed by `--force-reason`, staged-squash blocker note).
- Updated `docs/topic--setup-and-workflow.md`:
  - `along worktree merge <slug> [--squash|--ff]` flag contract.
  - Closing a worktree issue sequence from the primary repository.
- Ran `python scripts/along_kb_sync.py` (updated `llms-full.txt`; 818 relative links verified) and `python scripts/along_kb_sync.py --check` (exit 0).
- Ran `python scripts/along_exec.py lint scripts/alongkit/lifecycle.py scripts/alongkit/gates.py scripts/alongkit/worktree.py scripts/alongkit/commands/worktree.py docs/topic--cli-reference.md docs/topic--setup-and-workflow.md` -> all checks passed.
- Ran `python scripts/along_exec.py sanitize --check` -> `1677 files scanned, no banned characters`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (docs step; full suite runs in Wrap Quality Gate)
- Diff Scope Audit: EXECUTED (PASS) [docs/topic--cli-reference.md, docs/topic--setup-and-workflow.md, compiled llms-full.txt]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: DEGRADED (PASS) [static check; KB sync verified 818 root + 39 subproject links]
- Documentation Parity: EXECUTED (PASS) [along_kb_sync.py + --check]
- Clean Typography: EXECUTED (PASS) [1677 files scanned, 0 findings]
