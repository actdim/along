# Plan: Test suite leaves temp fixture directories behind

Execution Mode: Role-Based
Order: 10
Depends on: bug--test-runs-pollute-global-diagnostics (Order 9: introduces `alongkit.testenv`, `TestRun`, `rmtree_robust` and the run root that this plan extends)
Touches: scripts/alongkit/testenv.py, .along/scripts/test.py, tests/hermetic.py, tests/test_testenv.py, tests/test_zz_hermetic_suite.py, tests/test_parallel_closeout.py, tests/test_worktree.py, tests/test_test_runner.py, tests/test_destructive_command.py, tests/test_entity_reference_integrity.py, tests/test_lint_unstaged.py, tests/test_session_records.py, tests/test_git_gate_enforcement.py, tests/test_wrap_engine_writes.py, tests/test_shell_classification.py, docs/topic--setup-and-workflow.md

## Problem & Root Cause (verified in code)

Measured in `tests/` (git grep, 2026-12-17): 190 `tempfile.mkdtemp(` calls in 86 files, 140 `TemporaryDirectory(`
in 28 files, 217 `make_repo_fixture(` / `repo_fixture(` uses, 290 `shutil.rmtree(..., ignore_errors=True)` and only
14 `addCleanup(shutil.rmtree`. About 60 distinct prefixes are in use (`along-`, `along_`, `test-`, `commit-`, ...).

1. The dominant cause is not missing teardown. The files behind the largest leaking prefixes all have a `tearDown`
   (for example `tests/test_parallel_closeout.py` lines 65-67 and 211-213, `tests/test_destructive_command.py`
   line 52, `tests/test_lint_unstaged.py` line 64, `tests/test_shell_classification.py` line 110,
   `tests/test_worktree.py` lines 58-70). They call `shutil.rmtree(root, ignore_errors=True)`, which on Windows fails
   silently on the read-only files git writes under `.git/objects` and `.git/worktrees`, leaving the whole fixture.
2. `tests/hermetic.py` has the same pattern in its shared helpers: `repo_fixture()` (line ~203-215),
   `installer_checkout()` (line ~286-292), `isolated_home()` (`atexit.register(shutil.rmtree, raw, True)`, line ~230)
   and `_mkdtemp_outside_repo()` (line ~149). `make_repo_fixture()` (line ~157) returns a path "the caller removes".
3. `setUp` code that fails after `mkdtemp` but before the end of `setUp` never runs `tearDown` (unittest semantics),
   so `addCleanup` registered right after creation is the only reliable pattern (REQ-1).
4. xdist workers that are killed, and Ctrl+C, skip teardown entirely; nothing ever sweeps old directories.
5. `.along/scripts/test.py` line 710 creates `along-pytest-` and removes it with `ignore_errors=True` (line 733).

## Design / Decisions

### D1. Two layers: a run-scoped catch-all plus correct per-test cleanup

- Catch-all (this is what makes the acceptance criterion hold for the whole suite at once): `testenv.start_run()`
  from Order 9 additionally creates `<root>/tmp` and points `TMP`, `TEMP` and `TMPDIR` at it, and sets
  `tempfile.tempdir` to it in-process (Python caches the temp dir). Every `mkdtemp` / `TemporaryDirectory` /
  `mkstemp` of the run, in-process, in xdist workers and in engine child processes, lands inside the run root.
  `finish_run()` removes the root with `rmtree_robust`. A crashed test cannot leak outside the run root.
- Per-test cleanup (REQ-1, REQ-2) keeps peak disk use bounded during a run and is what the leak check (D3) measures.

### D2. Shared per-test API in `tests/hermetic.py` (one helper, the one Order 16 builds on)

```python
TEST_PREFIX = "along-test-"                       # REQ-3 common prefix
rmtree = testenv.rmtree_robust                    # REQ-2 shared Windows-safe removal

def temp_dir(test: unittest.TestCase, name: str = "") -> str
    # mkdtemp(prefix=f"along-test-{name}-") outside REPO_ROOT (reuses _mkdtemp_outside_repo),
    # test.addCleanup(rmtree, path) registered immediately (REQ-1)

def along_home(test: unittest.TestCase, seed_from: Optional[str] = None) -> str
    # per-test writable ALONG_HOME under temp_dir(test, "home"); optional testenv.seed_home(seed_from);
    # mock.patch.dict(os.environ, {"ALONG_HOME": path}) started and stopped via addCleanup;
    # hostconfig.clear_cache() on enter and exit

class HermeticTestCase(unittest.TestCase):
    def tmp(self, name: str = "") -> str          # temp_dir(self, name)
    def home(self, seed_from: Optional[str] = None) -> str   # along_home(self, seed_from)
```

- `make_repo_fixture()` default prefix becomes `along-test-fixture-`; `repo_fixture()`, `installer_checkout()`,
  `isolated_home()` and `_mkdtemp_outside_repo()` use `rmtree`. New keyword `make_repo_fixture(..., test=None)`:
  when a TestCase is passed it registers `addCleanup` itself.
- Order 16 (`feat--repo-test-along-home`) uses `along_home(self, seed_from=TESTS_ALONG_HOME)` for per-test live
  homes and `testenv.start_run(seed_home_from=...)` for a whole live run. Nothing here reads `tests/along-home/`.

### D3. Leak check (REQ-4) and stale-run sweep

- `testenv.finish_run(run)` returns a `RunReport(leftovers: List[str], removed: bool)` (replaces the `List[str]`
  return introduced by Order 9; its only callers are `test.py` and `conftest.py`); `leftovers` lists entries
  directly under `<root>/tmp` that still exist at the end of the suite (that is, a test did not clean up), grouped by
  prefix.
- Policy: a leftover whose name starts with `along-test-` (created through D2 helpers, which promise cleanup) FAILS
  the run with a list of directories and the module that created them is found by prefix. Leftovers with legacy
  prefixes (raw `mkdtemp` in not yet migrated tests) are printed as a `[Notice]` and removed with the root. This is
  exactly REQ-4 ("new `along-test-*` directories") without failing on the ~60 legacy prefixes on day one.
- Applied in both runner paths of `.along/scripts/test.py`: the unittest path (after `runner.run`, line ~794) and the
  xdist path (after the pytest subprocess, line ~731). It runs for every invocation, including positional module
  targets (exactly REQ-4's unit) and `-k` runs: tests clean up regardless of selection, so the check stays valid.
- `testenv.sweep_stale_runs(max_age_hours=24) -> int` at `start_run` (owner only): removes `along-test-run-*`
  directories in the system temp dir older than 24 h (killed runs). Age based, no PID probing (`os.kill(pid, 0)`
  terminates processes on Windows).

### D4. Mechanical migration of the leaking files (REQ-1 for the measured leakers)

The 11 files behind the 12 prefixes in the ticket switch to `hermetic.temp_dir(self, ...)` / `hermetic.rmtree`:
`tests/test_parallel_closeout.py` (`along-closeout-git-`, `-scenario-`, `-remote-`, `-test-`), `tests/test_worktree.py`
and `tests/test_test_runner.py` (`along-wt-test-`), `tests/test_destructive_command.py`,
`tests/test_entity_reference_integrity.py` (`along_entity_refs`), `tests/test_lint_unstaged.py` (`along-tlu-`),
`tests/test_session_records.py` (`along-record-git-`), `tests/test_git_gate_enforcement.py` (`along-gitgates-`),
`tests/test_wrap_engine_writes.py` (`along_wrap_engine`), `tests/test_shell_classification.py`
(`along-shell-result-`), plus `along-fixture-` through `tests/hermetic.py`. Behaviour of the tests is unchanged
(paths only); no assertion is edited.

### D5. Ratchet so the rest migrates over time

`tests/test_zz_hermetic_suite.py` gets `test_04_temp_cleanup_uses_hermetic_helper`: an AST scan of `tests/*.py`
(same style as `test_02`, line ~185) that fails when a file NOT listed in `LEGACY_RMTREE_IGNORE_ERRORS` calls
`shutil.rmtree(..., ignore_errors=True)` or `rmtree(x, True)`. The frozenset is generated once from the current tree
minus the files migrated in D4; it only shrinks. New tests cannot reintroduce the silent-failure pattern.

### D6. Legacy leftovers already on developer machines

`python .along/scripts/test.py --clean-temp [--yes]`: lists directories in the system temp dir older than 24 h whose
name starts with a prefix used by this suite (collected at runtime from `prefix="..."` literals in `tests/*.py` and
`tests/hermetic.py`, plus `along-test-`, `along-test-run-`, `along-pytest-`, `along-home-`), prints count and size,
and deletes them only with `--yes`. Never matches a bare `along` name, never follows links.

## Steps

### Step 1: Temp redirection, finish report, sweep (`alongkit.testenv`)
**Files**: `scripts/alongkit/testenv.py`, `tests/test_testenv.py`
- `<root>/tmp` + `TMP` / `TEMP` / `TMPDIR` + `tempfile.tempdir` in `start_run`; restore previous values in
  `finish_run` for the owner (in-process callers such as conftest).
- `RunReport`, leftovers grouping, `sweep_stale_runs`, `legacy_temp_candidates(prefixes, max_age_hours)`.
- Tests: child process inherits the redirected temp; `finish_run` reports an `along-test-x` leftover and a legacy
  leftover separately and removes both with the root; sweep removes an aged fake run root (mtime set back) and keeps a
  fresh one; read-only git fixture inside the root is removed.

### Step 2: Per-test API in `tests/hermetic.py`
**Files**: `tests/hermetic.py`, `tests/test_testenv.py`
- `TEST_PREFIX`, `rmtree`, `temp_dir`, `along_home`, `HermeticTestCase`; `make_repo_fixture(prefix="along-test-fixture-", test=None)`;
  `repo_fixture`, `installer_checkout`, `isolated_home`, `_mkdtemp_outside_repo` use `rmtree`.
- Tests: `temp_dir` cleanup runs even when the test body raises (use a nested `unittest.TestCase` run in-process);
  `along_home` restores `ALONG_HOME` after the test.

### Step 3: Runner integration (leak check, basetemp, clean-temp flag)
**Files**: `.along/scripts/test.py`, `tests/test_test_runner.py`
- Use `RunReport` from `finish_run` in both runner paths; leftovers with `along-test-` fail with exit 1 and a list.
- Remove the separate `along-pytest-` dir (lines 710-733): `--basetemp=<root>/pytest` (Order 9 already moved it).
- Parse `--clean-temp` and `--yes` before the syntax gate; they run D6 and exit without running tests.
- Tests: a fake leaking test module run through `test.py` exits 1 and names the leftover; `--clean-temp` without
  `--yes` deletes nothing.

### Step 4: Migrate the measured leakers
**Files**: the 11 test files listed in D4
- Replace `tempfile.mkdtemp(prefix=...)` + `tearDown` `shutil.rmtree(..., ignore_errors=True)` with
  `hermetic.temp_dir(self, "<old-name>")`; keep `tearDown` only for non-filesystem teardown.

### Step 5: Ratchet and docs
**Files**: `tests/test_zz_hermetic_suite.py`, `docs/topic--setup-and-workflow.md`
- `test_04_temp_cleanup_uses_hermetic_helper` with the generated legacy frozenset (D5).
- Docs: extend Order 9's "Test isolation" section with `hermetic.temp_dir`, `HermeticTestCase`, the leak check and
  `--clean-temp`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_testenv.py tests/test_test_runner.py tests/test_zz_hermetic_suite.py -q`
- `python .along/scripts/test.py tests/test_parallel_closeout.py tests/test_worktree.py tests/test_destructive_command.py tests/test_entity_reference_integrity.py tests/test_lint_unstaged.py tests/test_session_records.py tests/test_git_gate_enforcement.py tests/test_wrap_engine_writes.py tests/test_shell_classification.py -q`
  then check that no `along-test-run-*` and no new `along*` directory exists in `%TEMP%` (count before/after).
- Acceptance on Windows (operator, once): two consecutive full runs, `%TEMP%` `along*` count unchanged; then
  `python .along/scripts/test.py --clean-temp` to review the 11353 legacy directories and `--yes` to remove them.

## Requirement -> Step map
- REQ-1 (every temp dir removed on teardown, `addCleanup` right after creation) -> Step 2 (`temp_dir`), Step 4 (measured leakers), Step 5 (ratchet for the rest), Step 1 (catch-all for not yet migrated tests).
- REQ-2 (Windows-safe removal of git repos through one helper in `tests/hermetic.py`) -> Order 9 `rmtree_robust`, Step 2 (`hermetic.rmtree`).
- REQ-3 (one common prefix) -> Step 1 (`along-test-run-` root containing everything), Step 2 (`along-test-` per test).
- REQ-4 (hermetic check fails on new `along-test-*` leftovers, part of the default run) -> Step 1 (`RunReport`), Step 3.

## Risks & Edge Cases
- Longer paths: fixtures move from `%TEMP%\x` to `%TEMP%\along-test-run-XXXX\tmp\x` (+~30 chars). Deep git worktree
  fixtures could approach MAX_PATH on Windows without long-path support; `to_short_path` (hermetic.py line ~120)
  stays in use. Mitigation if hit: shorten the run root name (Q3).
- Gates that treat the temp dir as an allowed root (workspace containment "plus temp") read `tempfile.gettempdir()`
  in the same process or the inherited `TEMP` in children, so the redirected temp stays allowed consistently.
  `tests/test_workspace_containment.py` is in the verification set via the full run.
- Tests that build child env dicts from scratch drop `TEMP`; their children fall back to the system temp. D3 does not
  see those; they are caught only by the stale sweep of their own prefixes via `--clean-temp`.
- `tempfile.tempdir` is process-global: in-process callers other than the runner (conftest under raw pytest) restore
  it in `finish_run`.

## Open questions for the operator
- Q1: Should legacy-prefix leftovers (not created through `hermetic.temp_dir`) also fail the run instead of a notice?
  Proposed default: notice now; the D5 ratchet drives migration, and a later issue flips it to a failure once the
  legacy list is empty.
- Q2: `--clean-temp` scope: default proposed = prefixes from the suite, older than 24 h, dry-run unless `--yes`.
- Q3: Run root name: proposed default `along-test-run-XXXX` (readable, matches REQ-3); fall back to a shorter
  `along-t-XXXX` only if a Windows MAX_PATH failure shows up in Step 4.
