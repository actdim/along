# Plan: dependency links in a worktree are not uncommitted work

Execution Mode: Direct
Order: 6
Depends on: none
Touches: `scripts/alongkit/worktree.py`, `tests/test_worktree.py`, `docs/topic--setup-and-workflow.md`

## Problem & Root Cause
- `link_environment` creates `node_modules`, `.venv`, `venv`, `env` and `packages/*/node_modules` as links. A pattern
  with a trailing slash matches directories only, so git lists a symlink as untracked.
- `close_blockers` and `uncommitted_paths` count these entries.
- `_ensure_git_exclude` covers only Along's own paths.
- Checked on Windows: junctions are ignored correctly. A non-directory entry in their place gives
  `2 uncommitted change(s)`. `link_directory` tries a real symlink first on Windows, so an account that may create
  symlinks (Developer Mode) is expected to have the same defect; this was not run.

## Design / Decisions
- Add anchored patterns without a trailing slash (`/node_modules`) to the repository's `info/exclude`. Git reads this
  file from the common folder, so it also applies to the primary tree.
- Because of that, do not hide a user's folder by accident. `node_modules` and `.venv` are always dependencies. `venv`
  and `env` can be source folders: link them only when git already ignores them in the primary or they contain
  `pyvenv.cfg`. Otherwise print a note and do not link.
- Independently of the exclude file, Along ignores the links it created (REQ-2). This also covers worktrees made before
  the fix.
- Only an untracked link counts as harmless. A link staged with `git add -A` is still reported: it holds an absolute
  host path and must not be committed.

## Steps

### Step 1: Failing tests
**Files**: `tests/test_worktree.py`
- With `.venv/` and `node_modules/` in `.gitignore` and both folders present, plus `packages/a/node_modules`:
  `git status --porcelain` in a new worktree lists no link, and `git add -A` stages none.
- `close_blockers` and `uncommitted_paths` are empty for a worktree whose exclude entries were removed (an old one).
- A real untracked file next to the links is still reported by both, and so is a staged link.
- A regular file or folder the user put in place of the link is reported.
- merge, commit and wrap pass without `--force` or `--force-reason`; so does `worktree remove`.
- An unignored `env/` folder without `pyvenv.cfg` is not linked, and `git status` in the primary still lists it.
- Symlink cases run on Linux, and on Windows when the account may create symlinks; otherwise they skip with a reason. The
  junction case runs on Windows always.

### Step 2: Exclude the links
**Files**: `scripts/alongkit/worktree.py`
- `_ensure_git_exclude(repo_root, links=())`: one anchored pattern per dependency link, with `/` separators. Escape
  `\`, `*`, `?`, `[` and a trailing space in folder names.
- Compare whole lines, not substrings: `/node_modules` is contained in `/packages/a/node_modules`, and the current
  `entry not in content` check would skip it.
- Resolve the file with `git rev-parse --git-path info/exclude`, so a submodule or a separate git folder works.
- Call it after `link_environment`, with the links actually created. The session link is already covered by
  `.along/.session/`.
- Apply the rule for `venv` and `env` in `link_environment`.

### Step 3: Do not count the links
**Files**: `scripts/alongkit/worktree.py`
- `_is_created_link(worktree_path, rel)`: the path, or a parent of it, is in the manifest's `linked_dirs` and is still a
  link (`is_link`, which knows junctions).
- Use it for `??` entries in `close_blockers` and `uncommitted_paths`.
- Parse `git status --porcelain -z` in one shared helper. `close_blockers` strips the line before cutting the status
  columns, which loses the path of an entry like ` M a`. Keep the different treatment of projections in the two
  functions.

### Step 4: Documentation
**Files**: `docs/topic--setup-and-workflow.md`
- State which folders are linked, that `info/exclude` gets entries, and the rule for `venv` and `env`.

## Windows and Linux
- `linked_dirs` can hold `\` separators on Windows; normalise to `/` before comparing with git output.
- The existing tests `test_02` and `test_05` use bare `node_modules` and `.venv` folders without a `.gitignore`; they must
  keep passing unchanged.
- Removing a worktree must still leave the primary's folders intact (`test_05`).

## Verification
- `python .along/scripts/test.py tests/test_worktree.py -q`, then the full suite.
- Manual on Linux: the ticket's reproduction in this repository, whose `.gitignore` uses these patterns.
- Windows: the `python` CI job (`[ci: python]`).

## Out of scope
- Removing exclude entries when a worktree is deleted; they do no harm.

## Revision 2 (2026-12-29T18:32:30Z, along plan revise)

Reason: An unreadable worktree must not be removed as clean

Small additions to Steps 2 to 4, within the ticket's requirements:

- `close_blockers` reports a worktree whose git status cannot be read. It used to count as clean, and the wrap then
  removes the worktree with force.
- `docs/topic--cli-reference.md` says that dependency links do not hold `along worktree remove`.
- The fixture of `TestWorktreeLifecycleHardening` moved to a base class that the new tests share.
