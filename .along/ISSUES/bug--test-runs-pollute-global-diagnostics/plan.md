# Plan: Test runs must not write incidents into the real ~/.along/diagnostics

Execution Mode: Role-Based
Order: 9
Depends on: debt--unified-repo-config-yaml (Order 8) only for ordering; no code dependency (this plan adds no repo config reader or key)
Touches: scripts/alongkit/testenv.py (new), scripts/alongkit/diagnostics.py, scripts/along_feedback.py, .along/scripts/test.py, tests/conftest.py, tests/hermetic.py, tests/test_testenv.py (new), tests/test_feedback.py, tests/test_test_runner.py, docs/topic--cli-reference.md, docs/topic--setup-and-workflow.md

## Problem & Root Cause (verified in code)

1. `scripts/alongkit/diagnostics.py` lines 32-40 freeze every path at import time:
   `GLOBAL_ALONG_DIR = repo.global_along_dir()`, `DIAGNOSTICS_DIR`, `EVENTS_DIR`, `EXPORT_DIR`, `REPORT_FILE`.
   `alongkit/__init__.py` line 32 imports `diagnostics` eagerly, so the first `import alongkit` of a process decides
   where incidents go. `DiagnosticsStore.record_incident` (line 207) writes to the frozen `EVENTS_DIR` and then
   `update_report()` (line 381) rewrites the whole `REPORT.md` on every incident (this is why `REPORT.md` reached 1.31 MB).
2. `.along/scripts/test.py` never sets `ALONG_HOME`: it imports `alongkit` at line 28 and only sets
   `ALONG_TEST_RUNNER` and drops session variables at lines 579-583. Every in-process test therefore inherits the
   developer's real `~/.along`.
3. Live polluter today: `scripts/along_kb_search.py` `collect_all_entries()` lines 72-78 calls `try_record_incident`
   for every skipped file, and `tests/test_kb_search.py` `TestCollectorSkipReporting.test_kb_search_reports_skips_and_continues`
   (line ~190) runs it in-process with the malformed fixture `bug--broken-syntax.md` and no home override. That is the
   2020 `along_kb_search` entries.
4. Historical polluter: `tests/test_feedback.py` `test_06_cli_execution_flow` (line ~166) records `--component cli_test`
   through a child process with `ALONG_HOME=self.temp_dir`. `repo.global_along_dir()` honours `ALONG_HOME` only since
   commit 387b0250 (2026-12-14); before that the child wrote into the real home. The 1257 `cli_test` entries are
   legacy data; the test itself is already isolated today. Ticket text "cli_test ... writes" is therefore partly stale.
5. There is no way to remove the synthetic entries: `along feedback clear [--all]` (`along_feedback.py` line 282,
   handler line 360, `DiagnosticsStore.clear_incidents` line 315) clears by status only.

## Design / Decisions

### D1. One run-scoped hermetic environment, owned by the runner (answers ticket Q1)

New module `scripts/alongkit/testenv.py` (helpers live in `alongkit`, per AGENTS.md and `tests/test_alongkit.py`).
It is stdlib-only plus `alongkit.repo`, and it is the single fixture that Order 10 (`debt--test-temp-dir-leak`) and
Order 16 (`feat--repo-test-along-home`) extend. Public API (stable, documented in the module docstring):

```python
RUN_ROOT_ENV = "ALONG_TEST_RUN_ROOT"      # inherited by every child process of the run
RUN_PREFIX = "along-test-run-"            # run root directory name prefix in the system temp dir

@dataclass(frozen=True)
class TestRun:
    root: str          # <system temp>/along-test-run-XXXX
    along_home: str    # <root>/along-home  (empty, writable; diagnostics/ lands here)
    owner: bool        # True only in the process that created the root (removes it at finish)

def start_run(environ: MutableMapping[str, str] = os.environ,
              seed_home_from: Optional[str] = None,
              seed_files: Sequence[str] = ("config.yaml", ".env")) -> TestRun
def finish_run(run: TestRun) -> List[str]     # removes the root when owner; returns paths it could not remove
def seed_home(along_home: str, source_dir: str,
              files: Sequence[str] = ("config.yaml", ".env")) -> List[str]   # copy-only, never writes source_dir
def rmtree_robust(path: str, retries: int = 5, delay: float = 0.2) -> bool
```

- `start_run` reuses an inherited `ALONG_TEST_RUN_ROOT` (owner=False) so the `bootstrap.ensure_project_env` re-exec
  (test.py line 33), pytest-xdist workers and engine child processes share one root; otherwise it creates one
  (owner=True). It sets `ALONG_HOME=<root>/along-home` and `ALONG_TEST_RUN_ROOT` in `environ`, and calls
  `hostconfig.clear_cache()` lazily if `hostconfig` is already imported.
- `seed_files` / `seed_home` exist for Order 16: it calls `start_run(seed_home_from=<repo>/tests/along-home)` so that
  `config.yaml` (and `.env` when present) are COPIED into the writable temp home. `tests/along-home/` itself is never
  the `ALONG_HOME`, so `diagnostics/`, `.session/` and `envs/` can never appear there (Order 16 REQ-3). This plan
  calls `start_run()` without a seed (offline default, REQ-2 of Order 16 stays true).
- `rmtree_robust` is needed here already because the run root will contain git fixtures: on Windows read-only files
  under `.git/objects` make `shutil.rmtree(..., ignore_errors=True)` silently leave the tree. It uses
  `shutil.rmtree(onexc=...)` (Python 3.12+) or `onerror=` (older), clearing `stat.S_IWRITE` and retrying the failed
  call, then retries the whole removal `retries` times with `delay` for handles a child still holds. Returns
  `not os.path.exists(path)`. Order 10 reuses it everywhere.
- The runner never reads, copies or stats the real `~/.along` (settled decision 2).

### D2. Diagnostics resolve their directory at call time, and refuse the real home under the test runner

- Add `diagnostics._dirs() -> Tuple[str, str, str, str]` (diagnostics, events, export, report). If a caller replaced
  any of the module constants (the pattern `tests/test_feedback.py` uses through the `_FeedbackModule` proxy,
  `along_feedback.py` lines 59-65), the overridden constants win, exactly like `_effective_global_dir()` (line 67)
  does for the config; otherwise paths are computed from `repo.global_along_dir()` now. `ensure_dirs`,
  `record_incident`, `list_incidents`, `get_incident`, `mark_resolved`, `clear_incidents`, `update_report` and
  `along_feedback.FileTransport.send` (line 137, `EXPORT_DIR`) use `_dirs()`. The constants stay for compatibility.
- Fail-safe guard in `record_incident`: when `ALONG_TEST_RUNNER` is set and the resolved global dir equals the
  default real home `os.path.join(os.path.expanduser("~"), ".along")` while `ALONG_HOME` is unset, do not write;
  print one `[Warning]` line to stderr and return None. `isolated_home_env()` (hermetic.py line ~234) changes `HOME`,
  so its children compare against their own home and are unaffected. No false positive: a test that points the store
  at a temp dir (constant override or `ALONG_HOME`) still records.
- Incidents recorded while `ALONG_TEST_RUNNER` is set carry `metadata.environment = "test"`, so test data is
  separable by environment even inside a temp home.

### D3. Cleanup of the existing synthetic entries (answers ticket Q2)

`along feedback clear --synthetic [--dry-run]`: removes incidents whose `metadata.environment == "test"`, plus the
two legacy fingerprints observed in the real data, kept in one tuple `diagnostics.SYNTHETIC_FINGERPRINTS`:
`component == "cli_test"`, and `component == "along_kb_search"` with `"bug--broken-syntax.md"` in `error_message`.
It prints the count per fingerprint, regenerates `REPORT.md` once at the end (not per file), and with `--dry-run`
only counts. Not a one-time migration: the data lives on developer hosts, the operator runs it once when convenient.

## Steps

### Step 1: `alongkit.testenv` (shared hermetic run fixture)
**Files**: `scripts/alongkit/testenv.py` (new), `tests/test_testenv.py` (new)
- Implement `TestRun`, `start_run`, `finish_run`, `seed_home`, `rmtree_robust` as in D1. Library-module guard like
  `diagnostics.py` lines 9-15. No import of `hostconfig` at module level.
- Tests: owner vs inherited root; `ALONG_HOME` points inside the root; `seed_home` copies only the listed files and
  leaves the source untouched (mtime and listing); `rmtree_robust` removes a tree containing a read-only file (and a
  real `git init` + commit fixture, which creates read-only objects on Windows); `finish_run` on a non-owner keeps the root.

### Step 2: Lazy diagnostics paths, test-runner guard, environment tag
**Files**: `scripts/alongkit/diagnostics.py`, `scripts/along_feedback.py`, `tests/test_feedback.py`
- `_dirs()` and its use in every `DiagnosticsStore` method (lines 202-388) and `FileTransport.send`.
- Guard and `metadata.environment` stamp in `record_incident` (D2).
- Tests in `tests/test_feedback.py`: (a) changing `ALONG_HOME` after import moves where `record_incident` writes
  (regression for the import-time freeze); (b) with `ALONG_TEST_RUNNER=1`, no `ALONG_HOME` and a patched
  `os.path.expanduser` returning a temp "home", `record_incident` writes nothing and returns None; (c) the existing
  constant-override tests (setUp lines 23-38) still pass unchanged.

### Step 3: `along feedback clear --synthetic`
**Files**: `scripts/alongkit/diagnostics.py`, `scripts/along_feedback.py`, `tests/test_feedback.py`, `docs/topic--cli-reference.md`
- `DiagnosticsStore.clear_incidents(all_status=False, synthetic_only=False, dry_run=False) -> int` and
  `SYNTHETIC_FINGERPRINTS`; parser flags `--synthetic`, `--dry-run` on `p_clr` (line 282); handler line 360.
- Tests: mixed store (real incident, `cli_test`, kb_search broken-syntax, `environment: test`) -> only the three
  synthetic ones are removed; `--dry-run` removes nothing.
- Document the flags in `docs/topic--cli-reference.md` section `along feedback` (line ~618).

### Step 4: Runner and pytest bootstrap use the run fixture
**Files**: `.along/scripts/test.py`, `tests/conftest.py`, `tests/hermetic.py`, `tests/test_test_runner.py`, `docs/topic--setup-and-workflow.md`
- `test.py` `main()`: call `testenv.start_run()` right after the syntax gate and before `ALONG_TEST_RUNNER` is set
  (line ~579); wrap the rest of `main()` in `try/finally: testenv.finish_run(run)`; `sys.exit` calls stay but move
  inside the `try` so `finally` runs. The xdist branch (lines 694-768) passes the environment through unchanged and
  places `--basetemp` under `run.root` instead of the separate `along-pytest-` dir (line 710).
- `tests/conftest.py` `pytest_configure`: if `ALONG_TEST_RUN_ROOT` is unset (raw pytest from an IDE), call
  `testenv.start_run()` and register `finish_run` via `config.add_cleanup`.
- `tests/hermetic.py`: re-export `rmtree_robust` as `hermetic.rmtree`; `isolated_home()` (line ~224) creates its dir
  under the run root when set. (The per-test API `temp_dir` / `HermeticTestCase` arrives in Order 10.)
- `tests/test_test_runner.py`: a test that runs `test.py` on a one-test target with a fake `HOME` / `USERPROFILE`
  and asserts the child saw `ALONG_HOME` under `ALONG_TEST_RUN_ROOT` and that the run root is gone afterwards.
- Repo-local audit pollution (found by the Order 6 planner): this repo's `.along/diagnostics/hooks_audit.jsonl`
  holds 36 Stop denials under conversation id `ses-1`, a test fixture key. Find which test still runs the hook
  engine against the real repo (`git grep -n "ses-1" tests`, the Node plugin contract test is the first suspect)
  and make it run in a temp repo; add a guard that refuses audit/ledger writes into the real repo's `.along/`
  while `ALONG_TEST_RUN_ROOT` is set, with a test. If the entries are only historical, record that and keep the guard.
- Docs: add "Test isolation" to the testing section of `docs/topic--setup-and-workflow.md` (around line 176):
  run root, `ALONG_HOME`, no writes to the real home, `along feedback clear --synthetic`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_testenv.py tests/test_feedback.py tests/test_kb_search.py tests/test_test_runner.py -q`
- `python .along/scripts/test.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q` (helper placement and hermeticity guards).
- Manual, once, by the operator: note `along feedback list | wc -l`, run the full suite, compare (REQ-2); then
  `along feedback clear --synthetic --dry-run` and without `--dry-run`.
- `along sanitize`, `along lint` on changed files.

## Requirement -> Step map
- REQ-1 (runner points `ALONG_HOME` and diagnostics at a temp dir for every test process) -> Step 1, Step 2 (lazy paths make it effective after import), Step 4.
- REQ-2 (no new `along feedback list` entries after a full run) -> Step 2 (guard), Step 4, Verification manual check.
- Acceptance "synthetic entries can be cleared or separated by environment" -> Step 2 (`metadata.environment`), Step 3.

## Risks & Edge Cases
- Opt-in live tests (`tests/support/local_inference.py`, `ALONG_LIVE_INFERENCE=1`) currently resolve endpoints from
  the developer's real host config. After this plan they see an empty temp home and SKIP with "Local inference not
  configured". This is intended; Order 16 seeds the temp home from `tests/along-home/` via `start_run(seed_home_from=...)`.
  Until then live runs are skipped, not broken.
- `bootstrap.runtime_venv_dir()` uses `~/.along/venv` via `expanduser`, not `ALONG_HOME`, so the runtime venv is not
  re-created per run. Verified in `scripts/alongkit/bootstrap.py` line ~103.
- A developer's own Along session can record incidents into the real home while the suite runs; the runner therefore
  does not snapshot the real home (it would produce false positives and would read `~/.along`).
- Tests that build a child environment from scratch (no inherited `ALONG_HOME`) and do not set `HOME` would hit the
  D2 guard and record nothing; that is the fail-safe direction.
- `shutil.rmtree(onexc=)` exists only on 3.12+; the helper selects `onerror` on older interpreters.

## Open questions for the operator
- Q1: Should `along feedback clear --synthetic` also match any incident whose `repo_name` is a temp fixture name
  (for example `along-fixture-*`, `tmp*`)? Proposed default: no, only the two observed fingerprints plus
  `metadata.environment == "test"`, to avoid deleting real incidents from scratch repositories.
