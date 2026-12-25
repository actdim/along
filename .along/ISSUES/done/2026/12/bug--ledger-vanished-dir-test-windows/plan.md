# Plan: test_vanished_between_check_and_open passes on Windows CI

Issue: `bug--ledger-vanished-dir-test-windows` (milestone v5.0.0, blocks `task--release-v5-0-cut`).
Execution Mode: Direct (1 file: `tests/test_session_ledger_dirs.py`).
Verify: `tests/test_session_ledger_dirs.py` with normal and 8.3 short-form `TEMP`, the full suite, then the Windows CI run of the release.

## 1. Diagnosis (measured 2026-12-25)
- Same environment trigger as `bug--installer-current-test-env-dependent`: the GitHub Windows runner's `TEMP` is an 8.3 short form (`RUNNER~1`).
- `162d16b8` (2026-12-24, worktree remove keeps plan approval) made `append_event` resolve its context through `session.live_context`, which returns `os.path.realpath(ctx)`. On Windows `realpath` expands 8.3 names, so `append_event` opens the long-form events path.
- The test's `vanishing_open` patch compares `os.path.abspath(file)` with `os.path.abspath(session.events_path(self.root, slug))`, where `self.root` is the short form. The strings differ, the patch never fires, the write succeeds and `append_event` returns the record: `AssertionError: {...} is not None`.
- Reproduced locally: with `TEMP`/`TMP` pointing at a short-form folder the test fails exactly as on CI; with a long-form `TEMP` it passes.
- The product behavior is correct (one file, reached by its canonical name; the vanished-dir branch in `append_event` is unchanged). The defect is the test's string comparison of paths.

## 2. Change
- `tests/test_session_ledger_dirs.py`: `vanishing_open` compares `os.path.normcase(os.path.realpath(...))` of both paths, so it intercepts the events file whatever form of the path `append_event` uses. Check the other tests of the file for the same string comparison and apply the same comparison there if present.
- No product change.

## 3. Steps
1. `along start ledger-vanished-dir-test-windows`.
2. Change the comparison; run the file with a short-form `TEMP` (fails at HEAD, passes after) and with the normal `TEMP`.
3. Full suite `python .along/scripts/test.py`.
4. `/along-commit`, wrap with `--no-decisions`.
5. Back in `task--release-v5-0-cut`: push, one CI run `gh workflow run tests.yml --ref main -f jobs="python gates dashboard-ui"`; both blockers are confirmed there.

## 4. Out of scope
- A repo-wide audit of tests that compare paths as strings under a short `TEMP` (worth a separate debt issue: run the suite once with a short-form `TEMP` in CI or locally).
