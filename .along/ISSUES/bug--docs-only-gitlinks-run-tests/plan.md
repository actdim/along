# Plan: judge a submodule link by the files behind it

Execution Mode: Role-Based
Depends on: none
Touches: `scripts/alongkit/verify.py`, `scripts/alongkit/gates.py`, `scripts/along_commit.py`, `tests/test_docs_only_gitlinks.py` (new), `docs/topic--cli-reference.md`

## Problem & Root Cause
- `verify.docs_only_change` judges path names. Git reports a changed submodule as its folder, so `sub` is "not
  documentation" and `docs/site` is "documentation", whatever the submodule commits changed.
- Both effects were reproduced on temporary repositories: `sub` with an `.along`-only commit gives False, `docs/site`
  with a commit to `app.py` gives True.
- The function returns only a bool, so no caller can name the path that made the tests required.

## Design / Decisions
- One classifier in `verify.py` returns the first path that requires tests, with a reason, or None.
  `docs_only_change` stays as a wrapper, so `along wrap` needs no change of its own.
- A file behind a gitlink is documentation only when the rule accepts it both by its path in the submodule and by its
  path in the parent (`docs/site/app.json` fails the first, `packages/a/README.md` the second). The parent's location
  can make the result stricter, never looser.
- The two submodule commits are compared directly (`git diff <old> <new>`), so a moved-back link works as well.
- Renames count as a deletion and an addition: moving `src/a.py` to `docs/a.md` is a code change.
- `along commit` judges what the commit will contain, so uncommitted files in a submodule do not count there.
  `along wrap` judges the working tree, so they do.
- An added or removed submodule, or a folder replaced by one, has no range: tests run.
- Nothing is fetched. A missing commit is an unreadable range.

## Steps

### Step 1: Failing tests
**Files**: `tests/test_docs_only_gitlinks.py`
- Real temporary repositories with local submodules (`protocol.file.allow=always` passed per command, no global git
  config).
- Ticket plus `.along`-only gitlink: skipped. Ticket plus gitlink with code: tests run, output names `sub/app.py`.
- `docs/site` gitlink with code: tests run.
- `.along/scripts/test.py` changed in the submodule: tests run. Code renamed to `docs/*.md`: tests run.
- Unreadable range: old commit missing, submodule not initialized, submodule added, submodule removed. Tests run and the
  reason is printed.
- Nested submodule: documentation-only change is skipped, code change names `sub/nested/app.py`.
- A link staged with `git add`, then the submodule moves on: `along commit` without `--paths` judges the staged commit.
- Submodule with an uncommitted code file: ignored by commit, tests run in wrap.
- Repository without a first commit, and paths with spaces.

### Step 2: Read the files behind a gitlink
**Files**: `scripts/alongkit/verify.py`
- `git diff --raw -z --no-abbrev --no-renames HEAD` (`--cached` for the index) gives the mode and both commits; mode
  `160000` marks a gitlink. Its paths are relative to the git top level, so match them from there.
- For a working-tree change git prints a new commit of zeros: read `HEAD` of the submodule instead.
- Check that the folder is itself the top of a git repository before any command in it. In an uninitialized submodule
  git would answer from the parent repository.
- List the range with the same raw format and recurse into nested gitlinks, using the commits recorded in the trees.
- Any git failure gives "cannot read" with the submodule path, never an empty file list.

### Step 3: Classifier with a reason
**Files**: `scripts/alongkit/verify.py`
- `test_requiring_change(repo_root, paths, diff_for=None, source="worktree")` returns path and reason. `source` is
  `worktree` (range plus uncommitted files), `commit` (range up to the submodule's `HEAD`) or `index` (staged commit).
- Check gitlinks before the path rule; otherwise `docs/site` passes by its name.
- The version-only `package.json` exception applies behind a gitlink too, with the diff of the range, wherever the caller
  passes `diff_for`.
- Without a changed gitlink the result for every path stays as it is now. No git call when `paths` is empty.

### Step 4: Print the reason
**Files**: `scripts/along_commit.py`, `scripts/alongkit/gates.py`
- `along commit` passes `commit` for `--all` and `--paths`, `index` otherwise, and hands its result to `run_test_gate`,
  which then does not judge the files again.
- `run_test_gate` prints `tests: required by <path> (<reason>)` before the policy line. Callers that pass no files print
  nothing new.
- Policy `tests: none` keeps running its declared checks, as today.

### Step 5: Documentation
**Files**: `docs/topic--cli-reference.md`
- Extend "Docs-only skip": submodule links are judged by the files behind them, an unreadable range runs the tests, the
  output names the path.

## Windows and Linux
- Git prints `/` separators on both; join submodule paths with `/`.
- Compare the submodule folder with git's top level through `repo` path helpers: short names, drive-letter case and
  symlinked temporary folders differ in spelling.

## Verification
- `python .along/scripts/test.py tests/test_docs_only_gitlinks.py tests/test_verify_policy.py tests/test_wrap_atomicity.py tests/test_lifecycle_wrap.py -q`,
  then the full suite.
- Manual: the ticket's reproduction with `along commit` in a temporary repository.

## Out of scope
- Reuse of a green test run (`testruns.tree_hash`): a moved gitlink still changes the tree hash.
- The Stop gate, which judges edited files, not gitlinks.
