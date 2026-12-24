# Plan: Fix projection_protection false-positive with nested subproject External Children

Execution Mode: Direct

## Root Cause
`compile_issues_board()` in `scripts/alongkit/entities/projections.py` discovers nested `.along/` subprojects via `repo.find_agent_contexts(repo_root)` and renders `External Children:` lines on parent issues referenced via `parent:` from nested subprojects (both active and `done/`).

In `scripts/alongkit/gitgates.py`:
1. `_snapshot_from_index(repo_root, roots, dest)` runs `git ls-files -z -- <r>/.along`, which only extracts the exact `<r>/.along` directories in `roots` and omits nested `<r>/<subproject>/.along/` trees when those subprojects had no staged changes.
2. `_snapshot_from_tree(repo_root, roots, dest)` only copies `os.path.join(repo_root, root, ".along")` for each `root` in `roots`, omitting nested `<root>/<subproject>/.along/` trees during `check_ci` when only the parent context was in `roots`.

Consequently, `stale_projections()` recompiles `.along/ISSUES.md` without nested subproject `ISSUES/` files, omits `External Children:`, and raises a false-positive `[gate: projection-protection]` violation.

In addition, `scripts/alongkit/commands/gates.py` checks `elif opts.ci:` without `or opts.commit_range`, causing `along gates check --range HEAD~1..HEAD` (without `--ci`) to fall through to staged `check_pre_commit`.

## Planned Changes
1. **`scripts/alongkit/gitgates.py`**:
   - Add helper `_is_along_under_roots(path: str, roots: Sequence[str]) -> bool` matching any `.along/` file at or nested below any root in `roots` (without prefix collisions between sibling directories).
   - Update `_snapshot_from_index()` to list tracked files with `git ls-files -z` and filter with `_is_along_under_roots(f, roots)` before `git checkout-index`, matching how `sync_index_projections()` already snapshots nested `.along/` trees.
   - Update `_snapshot_from_tree()` to discover nested contexts under each root via `repo.find_agent_contexts(base_dir)` and copy every `.along/` directory (deduplicated, with `_SNAPSHOT_IGNORE`) into the snapshot.
2. **`scripts/alongkit/commands/gates.py`**:
   - Route `elif opts.ci or opts.commit_range:` to `gitgates.check_ci(...)` so `--range` works standalone as well as with `--ci`.
3. **`tests/test_git_gate_enforcement.py`**:
   - Add regression tests creating a parent `.along/` issue and a nested subproject (`templates/app/.along/ISSUES/done/...`) child issue with `parent:` pointing to the parent issue, syncing `.along/ISSUES.md` (emitting `External Children:`), and verifying:
     - `along gates check --worktree` passes (exit 0, no violations).
     - `along gates check` (staged / `check_pre_commit`) passes when staging parent `.along/ISSUES.md` (with untouched nested subproject already tracked in the index).
     - `along gates check --ci --range HEAD~1..HEAD` and `along gates check --range HEAD~1..HEAD` pass with no `projection_protection` false positive.
     - A genuinely stale `.along/ISSUES.md` (missing `External Children:`) still fails `projection_protection` in both staged and range modes.

## Verification
- Run `python -m unittest tests.test_git_gate_enforcement -v`
- Run full test suite via `python .along/scripts/test.py`
- Run `along gates check` before commit.
