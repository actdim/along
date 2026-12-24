# Plan: Test suite leaves temp fixture directories behind

Execution Mode: Role-Based
Order: 10
Depends on: bug--test-runs-pollute-global-diagnostics (Order 9: introduces `alongkit.testenv`, `TestRun`, `rmtree_robust` and the run root that this plan extends)
Children: bug--test-runs-pollute-global-diagnostics (`parent: debt--test-temp-dir-leak`; lands first as Order 9; this parent closes after it)
Line numbers below re-verified 2026-12-18 against HEAD 7a9d57ab (before Order 9; after Order 9 the `test.py` lines shift by a few lines, find the code by the quoted text).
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
- Signatures (exact):
  `@dataclass(frozen=True) class RunReport: leftovers: List[str]; removed: bool` (leftovers are absolute paths,
  sorted, `along-test-*` first); `finish_run(run: TestRun) -> RunReport`;
  `sweep_stale_runs(max_age_hours: float = 24, temp_root: Optional[str] = None) -> int` (count removed; `temp_root`
  defaults to the ORIGINAL system temp saved by `start_run` before redirection, never `<root>/tmp`);
  `legacy_temp_candidates(prefixes: Sequence[str], max_age_hours: float = 24, temp_root: Optional[str] = None) -> List[str]`
  (directories only, `os.path.islink` entries skipped, names equal to `along` never matched).
- `start_run` saves the previous `TMP` / `TEMP` / `TMPDIR` / `tempfile.tempdir` values on the `TestRun`
  (new field `saved_temp: Dict[str, Optional[str]]`, `field(default_factory=dict)`); `finish_run` restores them only
  when `run.owner`.
- Tests in `tests/test_testenv.py` (new class `TestTempRedirection`; each test uses its own `environ` dict and restores
  `tempfile.tempdir` with `addCleanup`):
  - `test_child_process_inherits_redirected_temp`: after `start_run(environ)`, `subprocess.run([sys.executable, "-c",
    "import tempfile; print(tempfile.gettempdir())"], env=environ)` prints a path under `<root>/tmp`.
  - `test_finish_run_reports_and_removes_leftovers`: create `<root>/tmp/along-test-x` and `<root>/tmp/legacy-y` ->
    `report.leftovers` lists both (`along-test-x` first), `report.removed is True`, root gone.
  - `test_finish_run_restores_temp_for_owner`: `tempfile.tempdir` equals its pre-run value after `finish_run`.
  - `test_sweep_removes_only_aged_run_roots`: in a temp `temp_root`, two `along-test-run-*` dirs, one with
    `os.utime` set 25 h back -> returns 1, the fresh one remains.
  - `test_legacy_candidates_skip_links_and_bare_along`: `temp_root` with `along` (dir), `along-tlu-1` (aged),
    `along-tlu-2` (fresh) -> returns only `along-tlu-1`.

### Step 2: Per-test API in `tests/hermetic.py`
**Files**: `tests/hermetic.py`, `tests/test_testenv.py`
- `TEST_PREFIX`, `rmtree`, `temp_dir`, `along_home`, `HermeticTestCase`; `make_repo_fixture(prefix="along-test-fixture-", test=None)`;
  `repo_fixture`, `installer_checkout`, `isolated_home`, `_mkdtemp_outside_repo` use `rmtree`.
- Signatures (exact): `temp_dir(test: unittest.TestCase, name: str = "") -> str`,
  `along_home(test: unittest.TestCase, seed_from: Optional[str] = None) -> str`,
  `make_repo_fixture(prefix: str = "along-test-fixture-", ..., test: Optional[unittest.TestCase] = None)` (keep the
  existing parameters between `prefix` and `test` unchanged, `test` is keyword-only at the end).
  `repo_fixture()` (line 204, `shutil.rmtree` at 215), `installer_checkout()` (line 286, rmtree at 292),
  `isolated_home()` (line 224, `atexit.register(shutil.rmtree, raw, True)` at 230 -> `atexit.register(rmtree, raw)`),
  `_mkdtemp_outside_repo()` (line 139, rmtree at 149) switch to `rmtree`.
- Tests in `tests/test_testenv.py` (class `TestHermeticHelpers`):
  - `test_temp_dir_removed_when_test_body_raises`: define an inner `unittest.TestCase` whose test calls
    `hermetic.temp_dir(self, "x")`, stores the path, then raises; run it with `unittest.TextTestRunner(stream=io.StringIO())`
    -> result has 1 error and the stored path no longer exists.
  - `test_temp_dir_uses_common_prefix`: basename starts with `along-test-x-`.
  - `test_along_home_restores_env`: inner test calls `hermetic.along_home(self)` and records `os.environ["ALONG_HOME"]`;
    after the inner run `os.environ.get("ALONG_HOME")` equals its value before.
  - `test_make_repo_fixture_registers_cleanup_with_test`: inner test calls `make_repo_fixture(test=self)` -> path gone
    after the inner run.

### Step 3: Runner integration (leak check, basetemp, clean-temp flag)
**Files**: `.along/scripts/test.py`, `tests/test_test_runner.py`
- Use `RunReport` from `finish_run` in both runner paths; leftovers with `along-test-` fail with exit 1 and a list.
  Exact output: `[Error] Leak check: <n> temp director(y|ies) created through tests/hermetic.py were not removed:`
  then one `  - <basename>` line each; legacy leftovers print
  `[Notice] <n> legacy temp director(y|ies) left by tests not yet using hermetic.temp_dir (removed with the run root): <prefixes>`.
  The exit-1 for leftovers applies only when the tests themselves passed; a failing run keeps its own exit code.
- `--basetemp` already lives in `<root>/pytest` after Order 9 (the `along-pytest-` `mkdtemp` at line 710 and its
  rmtree at line ~733 were removed there); verify, do not reintroduce it.
- Parse `--clean-temp` and `--yes` in `main()` (line 563) BEFORE the syntax gate (line 571); with `--clean-temp`
  print `<n> director(y|ies), <size> MB` plus one path per line, delete only with `--yes`, then `sys.exit(0)`
  without starting a run.
- Tests in `tests/test_test_runner.py`:
  - `test_leak_check_fails_on_hermetic_leftover`: temp module whose test creates
    `os.path.join(tempfile.gettempdir(), "along-test-leak-x")` and does not remove it; run `test.py <module> -q` as a
    child with `hermetic.isolated_home_env()` -> exit 1, stderr contains `Leak check` and `along-test-leak-x`.
  - `test_leak_check_notice_for_legacy_leftover`: same with `legacy-leak-x` -> exit 0, stderr contains `[Notice]`.
  - `test_clean_temp_without_yes_deletes_nothing`: child env with `TMP`/`TEMP`/`TMPDIR` set to a temp dir holding an
    aged `along-tlu-old` -> exit 0, output lists it, directory still exists.

### Step 4: Migrate the measured leakers
**Files**: the 11 test files listed in D4
- Replace `tempfile.mkdtemp(prefix=...)` + `tearDown` `shutil.rmtree(..., ignore_errors=True)` with
  `hermetic.temp_dir(self, "<old-name>")`; keep `tearDown` only for non-filesystem teardown.
  Verified sites (2026-12-18): `tests/test_parallel_closeout.py` mkdtemp lines 58, 199, 304, 672 and rmtree lines 67,
  213, 309, 596, 694-695; `tests/test_destructive_command.py` 40/53 and 104/108 (keep the `os.path.realpath(...)`
  wrapper around `temp_dir`); `tests/test_lint_unstaged.py` 52/65; `tests/test_shell_classification.py` 94/114;
  `tests/test_worktree.py` rmtree lines 70, 83, 233, 521, 592, 615 (line 318 removes `.git/worktrees` as part of a
  test scenario: leave it). The other files: find with `git grep -n "mkdtemp\|rmtree" <file>`.
  For a `mkdtemp` inside a test method body (not `setUp`) wrapped in `try/finally: shutil.rmtree(...)`, replace the
  pair with `path = hermetic.temp_dir(self, "<name>")` and drop the `finally` rmtree.
  No assertion line changes; if a test fails after the path swap, stop and report it instead of editing the assertion.

### Step 5: Ratchet and docs
**Files**: `tests/test_zz_hermetic_suite.py`, `docs/topic--setup-and-workflow.md`
- `test_04_temp_cleanup_uses_hermetic_helper` in class `TestSuiteLeavesTheRepositoryAlone` (line 141, after `test_03`
  at line 199) with module-level `LEGACY_RMTREE_IGNORE_ERRORS: frozenset[str]` of `tests/<file>.py` names, generated
  once by running the same AST scan on the tree after Step 4 and pasting the sorted result. The scan flags a
  `Call` whose func is `shutil.rmtree` or name `rmtree` with keyword `ignore_errors` truthy or a second positional
  argument `True`. Failure text: `<file>:<line>: shutil.rmtree(..., ignore_errors=True) fails silently on Windows; use
  hermetic.temp_dir / hermetic.rmtree`. `tests/hermetic.py` itself is not in the frozenset (it must be clean after Step 2).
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

## Commands (in order)
```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_testenv.py tests/test_test_runner.py tests/test_zz_hermetic_suite.py -q
python .along/scripts/test.py tests/test_parallel_closeout.py tests/test_worktree.py tests/test_destructive_command.py tests/test_entity_reference_integrity.py tests/test_lint_unstaged.py tests/test_session_records.py tests/test_git_gate_enforcement.py tests/test_wrap_engine_writes.py tests/test_shell_classification.py tests/test_workspace_containment.py -q
along lint scripts/alongkit/testenv.py .along/scripts/test.py tests/hermetic.py docs/topic--setup-and-workflow.md
along sanitize
```
Expected: all runs exit 0 with no `Leak check` error; no `along-test-run-*` directory remains in the system temp dir
after each run; lint and sanitize clean. The full suite (`python .along/scripts/test.py -q`, acceptance criterion)
is run once by the operator or CI, not as the only check.

## Definition of done
- [x] AC "Two consecutive full runs on Windows leave no new `along*` directories in `%TEMP%`": run-root catch-all
      (Step 1) + per-test cleanup (Steps 2, 4) implemented; Step 4 batch (11 files, `-n auto`) measured
      `along*` 23262 -> 23262 (`along-test-run-*`: 0). Operator-only manual check still pending (not executed
      by agent): two consecutive full runs with before/after `%TEMP%` count, then
      `python .along/scripts/test.py --clean-temp` and `--yes` to remove the historical legacy directories.
- [x] AC "Shared cleanup helper in `tests/hermetic.py` handles read-only git objects on Windows": `hermetic.rmtree`
      = `testenv.rmtree_robust` (Order 9), used by every helper in `tests/hermetic.py` (Step 2) and covered by
      `test_rmtree_robust_removes_git_fixture`.
- [x] AC "Leak check from REQ-4 is part of the default run": `RunReport` evaluated in both runner paths for every
      invocation (Step 3, `test_leak_check_fails_on_hermetic_leftover`, `test_leak_check_notice_for_legacy_leftover`).
- [x] AC "`python .along/scripts/test.py -q` passes": verified via Wrap Quality Gate full run (not pre-run manually).
- [x] Ratchet `test_04_temp_cleanup_uses_hermetic_helper` green (and added to xdist `meta_suite` in `test.py`);
      `docs/topic--setup-and-workflow.md` updated and `along_kb_sync.py --check` green.
- [x] Child bug--test-runs-pollute-global-diagnostics is done (`7d135d8e`) before this parent is wrapped.

## Decisions taken
- Q1 legacy-prefix leftovers: `[Notice]` now, failure only for `along-test-*`; a later issue flips it once
  `LEGACY_RMTREE_IGNORE_ERRORS` is empty. (default, operator may override)
- Q2 `--clean-temp` scope: suite prefixes only, older than 24 h, dry-run unless `--yes`. (default, operator may override)
- Q3 run root name: `along-test-run-XXXX`; shorten to `along-t-XXXX` only if a MAX_PATH failure appears in Step 4,
  and report it. (default, operator may override)
- Test config level (operator 2026-12-18): `tests/along-home/` is only ever a seed source (`seed_from`), never a
  writable `ALONG_HOME`.

## Do not
- Do not edit test assertions or expected values; only temp-dir creation/removal lines change.
- Do not delete the 11353 legacy directories from code or tests; `--clean-temp --yes` is the operator's action.
- Do not touch the real `~/.along` or this repo's `.along/` from any test or helper.
- Do not follow symlinks or match a bare `along` name in `--clean-temp` / `sweep_stale_runs`.
- Do not change Order 9's public `testenv` API except the documented `finish_run` return type (`RunReport`).
- Do not touch `tests/along-home/` (Order 16) or projections by hand.
