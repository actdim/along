# Plan: the migration stays inside its own state

Issue: `bug--migration-walks-worktrees`.
Execution Mode: Direct (two source files, one subsystem).

## 1. What happens today
- `.along/worktrees/<slug>/` is a full checkout of another branch. It lies inside `.along/`
  because `along worktree create` puts it there.
- Three places of `scripts/migrate_protocol.py` scan folders without limits:
  `_v2_0_inject_protocol_frontmatter` and `step_repair_legacy_frontmatter_colons` walk the
  whole `.along/` (only the backup folder is skipped), and
  `_v2_0_update_agents_protocol_markers` globs `<repo>/**/AGENTS.md`.
  So the migration reads, and can rewrite, files of another worktree and of packages in
  `node_modules`.
- A file that cannot be opened (here: a path longer than 260 characters on Windows) ends the
  run with a traceback; only `UnicodeDecodeError` is handled.
- `_should_run_migrations` re-runs the whole version chain on every update while `.agents/`
  exists, although the migration itself keeps `.agents/` when it holds files that are not
  Along's. In the Along repository this is permanent.

## 2. Steps
1. One helper in `scripts/alongkit/migration.py`: an iterator over the files of a state
   directory that a migration may touch. It prunes `worktrees`, `node_modules`, `.git`, the
   backup folder and the other folders that `repo.py` already lists as not Along state (one
   list, imported, not a second copy). A second helper finds `AGENTS.md` files of this
   context: the same pruning, and it does not enter a nested repository (a folder with its own
   `.git`) or a nested Along context.
2. `migrate_protocol.py`: the three scans of section 1 use the helpers. A file that fails with
   `OSError` is recorded through `mig.note_skipped` with the reason and the run goes on.
3. `_should_run_migrations`: `.agents/` forces the chain only when it still holds something
   the migration would move (Along entities or hooks), using the same check that decides
   "keep: .agents"; a folder with only foreign files does not.
4. Tests in `tests/test_migration.py`:
   - a repository with `.along/worktrees/x/` and `.along/x/node_modules/` holding `.md` files
     with front matter and an `AGENTS.md` with the old marker: after `--apply` (forced chain)
     their bytes are unchanged, the backup holds none of them, the exit code is 0;
   - an unreadable file (open patched to raise `OSError`) is listed as skipped, exit code 0;
   - a repository at the current version with a foreign file in `.agents/` reports "nothing
     to do" and writes `.along/.layout-revision` through the heal pass;
   - a structural test: `migrate_protocol.py` has no `os.walk` or recursive `glob` over a state
     directory or the repository root outside the helpers.
5. Docs: `docs/topic--migrations.md`, section 2 ("What the Engine Is Allowed To Do"): the
   folders a migration never enters; `CHANGELOG.md`.
6. Verify: `python .along/scripts/test.py`, `along lint`, `along sanitize`.
7. Commit via `/along-commit`. The user refreshes the installed engine
   (`along update --global`), then `along update` in this repository: it must exit 0 and write
   `.along/.layout-revision`. That file goes into a commit, and `debt--installed-engine-drift`
   is then wrapped with its last criterion met.

## 3. Requirements coverage
- REQ-1: steps 1, 2, test 1 and the structural test.
- REQ-2: step 2, test 2.
- REQ-3: step 3, test 3.

## 4. Not in this plan
- The empty leftover folder `.along/worktrees/affected-mode-test-live-tree` and other worktree
  lifecycle gaps: `bug--worktree-start-remove-gaps`.
- Linux test run gaps: `debt--linux-test-run-gaps`.
