# Plan: Minimal Workspace Root Hygiene Guards

Execution Mode: Direct
Verify Policy: required

## Summary

Add three minimal, zero-state hygiene guards (~40 lines total, zero new hooks, zero new `state.json` fields):
1. `tests/hermetic.py`: guard `_mkdtemp_outside_repo(prefix)` so `make_repo_fixture`, `isolated_home_dir`, and `copy_checkout` never create temp dirs inside `REPO_ROOT`.
2. `scripts/alongkit/lifecycle.py` + `scripts/alongkit/commands/doctor.py`: add `empty_untracked_root_dirs(repo_root)` (scans `os.scandir(repo_root)` for empty non-hidden, non-gitignored directories) and report them in `along doctor`.
3. `scripts/alongkit/lifecycle.py` + `scripts/along_wrap.py`: add `new_root_entries(repo_root, paths)` (compares top-level segments against `git ls-tree --name-only HEAD`, ignoring standard Along protocol entries) and `--allow-new-root` flag on `along wrap`; block unexpected new root entries before wrap mutations unless `--allow-new-root` is passed, and warn if unattributed dirty files remain.

## Verification
- Add focused unit tests in `tests/test_root_hygiene.py`.
- Run `along test` and `along doctor`.
