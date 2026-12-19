# Plan: Test runs must not write incidents into the real ~/.along/diagnostics

Execution Mode: Role-Based
Order: 9
Depends on: debt--unified-repo-config-yaml (Order 8) only for ordering; no code dependency (this plan adds no repo config reader or key)
Touches: scripts/alongkit/testenv.py (new), scripts/alongkit/diagnostics.py, scripts/along_feedback.py, scripts/alongkit/hooks/config.py, .along/scripts/test.py, tests/conftest.py, tests/hermetic.py, tests/test_testenv.py (new), tests/test_feedback.py, tests/test_test_runner.py, tests/test_hook_audit_guard.py (new), docs/topic--cli-reference.md, docs/topic--setup-and-workflow.md
Parent: debt--test-temp-dir-leak (this child lands first, Order 9; the parent, Order 10, extends `alongkit.testenv` and closes after it)
Line numbers below re-verified 2026-12-18 against HEAD 7a9d57ab.

## Problem & Root Cause (verified in code)

1. `scripts/alongkit/diagnostics.py` lines 32-39 freeze every path at import time:
   `_INITIAL_GLOBAL_ALONG_DIR = repo.global_along_dir()` (line 32), `GLOBAL_ALONG_DIR` (33), `DIAGNOSTICS_DIR` (34),
   `EVENTS_DIR` (35), `EXPORT_DIR` (36), `REPORT_FILE` (37), `GLOBAL_CONFIG_FILE` (39).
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
   handler line 361, `DiagnosticsStore.clear_incidents` line 315) clears by status only.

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
  `along_feedback.py` lines 59-66), the overridden constants win, exactly like `diagnostics._effective_global_dir()` (diagnostics.py line 67)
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
- Tests in `tests/test_testenv.py` (class `TestRunFixture`; every test passes its own `environ` dict, never
  `os.environ`, and removes what it creates with `addCleanup`):
  - `test_start_run_creates_owned_root`: `environ={}` -> `run.owner is True`, `os.path.isdir(run.root)`,
    basename starts with `along-test-run-`, `environ["ALONG_TEST_RUN_ROOT"] == run.root`,
    `environ["ALONG_HOME"] == os.path.join(run.root, "along-home")` and that dir exists and is empty.
  - `test_start_run_reuses_inherited_root`: `environ={"ALONG_TEST_RUN_ROOT": <existing tmp dir>}` -> `owner is False`,
    same root, no new directory under `tempfile.gettempdir()` with the prefix.
  - `test_finish_run_non_owner_keeps_root`: root still exists after `finish_run`; owner variant -> root gone, returns `[]`.
  - `test_seed_home_copies_listed_files_only`: source dir with `config.yaml`, `.env`, `other.txt` -> only the first
    two copied; source listing and `os.stat(...).st_mtime_ns` of each source file unchanged.
  - `test_rmtree_robust_removes_readonly_file`: file with `os.chmod(path, stat.S_IREAD)` -> returns True, path gone.
  - `test_rmtree_robust_removes_git_fixture`: `git init`, write file, `git add`, `git commit -m x` (with
    `-c user.email=t@t -c user.name=t`) in a temp dir -> returns True, path gone.

### Step 2: Lazy diagnostics paths, test-runner guard, environment tag
**Files**: `scripts/alongkit/diagnostics.py`, `scripts/along_feedback.py`, `tests/test_feedback.py`
- `_dirs()` and its use in every `DiagnosticsStore` method (lines 202-388) and `FileTransport.send`.
- Guard and `metadata.environment` stamp in `record_incident` (D2).
- Guard warning text (exact): `[Warning] diagnostics: refusing to record an incident into the real ~/.along while the
  test runner is active (set ALONG_HOME).`
- Tests in `tests/test_feedback.py` (new class `TestDiagnosticsHomeResolution`; temp dirs via `tempfile.mkdtemp` +
  `addCleanup(shutil.rmtree, path, True)`; env changes via `mock.patch.dict(os.environ, ...)`):
  - `test_record_incident_follows_along_home_set_after_import`: set `ALONG_HOME=<tmpA>`, record, then
    `ALONG_HOME=<tmpB>`, record -> one event file in each `<tmp>/diagnostics/events/`.
  - `test_guard_refuses_real_home_under_test_runner`: `ALONG_TEST_RUNNER=1`, `ALONG_HOME` removed, `os.path.expanduser`
    patched to map `~` to `<tmpH>` -> `record_incident(...)` returns None, `<tmpH>/.along/diagnostics/events` does not
    exist, stderr contains `refusing to record an incident`.
  - `test_incident_tagged_test_environment`: with `ALONG_TEST_RUNNER=1` and `ALONG_HOME=<tmp>` ->
    `payload["metadata"]["environment"] == "test"`.
  - Existing constant-override tests (setUp lines 23-38) pass unchanged.

### Step 3: `along feedback clear --synthetic`
**Files**: `scripts/alongkit/diagnostics.py`, `scripts/along_feedback.py`, `tests/test_feedback.py`, `docs/topic--cli-reference.md`
- `DiagnosticsStore.clear_incidents(all_status=False, synthetic_only=False, dry_run=False) -> int` and
  `SYNTHETIC_FINGERPRINTS`; parser flags `--synthetic`, `--dry-run` on `p_clr` (line 282-283); handler line 361
  becomes `count = DiagnosticsStore.clear_incidents(all_status=args.all, synthetic_only=args.synthetic, dry_run=args.dry_run)`
  and prints `Cleared <n> synthetic incident(s)` (or `Would clear <n> synthetic incident(s)` with `--dry-run`),
  followed by one line per fingerprint `  <fingerprint>: <n>`.
- Tests in `tests/test_feedback.py` (reuse the class with the constant-override `setUp`):
  `test_clear_synthetic_removes_only_synthetic` (four event files: real `component="wrap"`, `component="cli_test"`,
  `component="along_kb_search"` with `error_message` containing `bug--broken-syntax.md`, and
  `metadata.environment="test"` -> return value 3, only the real one remains, `REPORT.md` rewritten once:
  patch `DiagnosticsStore.update_report` and assert `call_count == 1`) and
  `test_clear_synthetic_dry_run_removes_nothing` (same store, `dry_run=True` -> returns 3, all four files remain).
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
- `tests/test_test_runner.py`: `test_runner_points_along_home_into_run_root`: write a one-test module into a temp
  dir that prints `os.environ["ALONG_HOME"]` and `os.environ["ALONG_TEST_RUN_ROOT"]` to a temp output file; run
  `.along/scripts/test.py <module> -q` as a child via `hermetic.isolated_home_env()` with `ALONG_TEST_RUN_ROOT`,
  `ALONG_HOME` popped; assert exit 0, `ALONG_HOME` starts with `ALONG_TEST_RUN_ROOT`, the run root no longer exists
  afterwards, and `<fake home>/.along` was not created.
- `test.py` exact placement: `run = testenv.start_run()` immediately after the syntax-gate block (line 573) and
  before `os.environ["ALONG_TEST_RUNNER"] = "1"` (line 579). The xdist branch: replace
  `pytest_tmp_root = tempfile.mkdtemp(prefix="along-pytest-")` (line 710) with
  `pytest_tmp_root = os.path.join(run.root, "pytest")` and drop its `shutil.rmtree` in the `finally` (line ~733);
  `finish_run` removes it.
- Repo-local audit pollution (found by the Order 6 planner): this repo's `.along/diagnostics/hooks_audit.jsonl`
  holds `ses-1` entries (Node plugin contract test payload). Verified 2026-12-18: they are HISTORICAL. The newest
  `ses-1` entry is dated 2026-11-22; `git grep ses-1 -- tests` finds no current test using it (only `pi-ses-1` in
  `tests/test_hooks_pi.py`, an in-memory payload); the source was fixed by the done issues
  `bug--opencode-plugin-test-hermeticity` and `bug--opencode-runtime-integration-defects`. Do not hunt further.
  Keep the guard (fail-safe for the future):
  - `scripts/alongkit/testenv.py`: add `checkout_root() -> str` (the Along checkout containing this module:
    `os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))`) and
    `refuses_repo_write(repo_root: str) -> bool`: True only when `ALONG_TEST_RUN_ROOT` is set in `os.environ` and
    `repo.canonical_path(repo_root) == repo.canonical_path(checkout_root())`.
  - `scripts/alongkit/hooks/config.py` `record_audit_entry` (line 254): after `repo_root` is resolved (line ~268),
    `if testenv.refuses_repo_write(repo_root): return` (import `testenv` inside the function to keep import cost
    unchanged). No other writer is changed.
  - Test `tests/test_hook_audit_guard.py`:
    `test_audit_write_into_checkout_refused_under_test_run` (patch env `ALONG_TEST_RUN_ROOT=<tmp>`, call
    `record_audit_entry(testenv.checkout_root(), event, deny_result, HookMode.ENFORCE)` with `mock.patch` on
    `alongkit.repo.ensure_diagnostics_dir` and assert it was NOT called) and
    `test_audit_write_into_temp_repo_allowed_under_test_run` (temp dir with `.along/`, same env; assert
    `<tmp>/.along/diagnostics/hooks_audit.jsonl` exists and holds one JSON line with `"decision": "deny"`).
    Build `event` / `deny_result` (`HookEvent`, `GateResult`, `HookMode`) exactly as
    `tests/test_hooks_audit_scrubbing.py` lines 117-132 do.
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

## Commands (in order)
```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_testenv.py tests/test_feedback.py tests/test_hook_audit_guard.py tests/test_hooks_audit_scrubbing.py tests/test_kb_search.py tests/test_test_runner.py -q
python .along/scripts/test.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q
along lint scripts/alongkit/testenv.py scripts/alongkit/diagnostics.py scripts/along_feedback.py scripts/alongkit/hooks/config.py .along/scripts/test.py tests/conftest.py tests/hermetic.py docs/topic--cli-reference.md docs/topic--setup-and-workflow.md
along sanitize
```
Expected: every test run exits 0 with a non-zero test count; `along lint` reports no errors; `along sanitize`
reports no typography findings. `tests/test_alongkit.py` must pass with the new module in `scripts/alongkit/`
(helper placement check).

## Definition of done
- [x] AC "A test run leaves ~/.along/diagnostics/events unchanged" (automated checks verified; operator manual count check on real `~/.along` remains operator-only): `test.py` and raw pytest set `ALONG_HOME` into the
      run root (Step 4, `test_runner_points_along_home_into_run_root`); diagnostics resolve paths at call time
      (`test_record_incident_follows_along_home_set_after_import`); the guard refuses the real home
      (`test_guard_refuses_real_home_under_test_runner`). Real `~/.along` was not read, inspected via stat, or written by tests or runner.
- [x] AC "Synthetic entries can be cleared or separated by environment": `metadata.environment == "test"`
      (`test_incident_tagged_test_environment`) and `along feedback clear --synthetic [--dry-run]` (Step 3 tests),
      documented in `docs/topic--cli-reference.md`.
- [x] AC "Automated tests passing": targeted Step 1-4 checks, `along lint`, `along sanitize`, and `along_kb_sync.py --check` green (full suite runs in Wrap Quality Gate).
- [x] Audit guard in `record_audit_entry` with its two tests; `ses-1` entries recorded as historical (no fix needed).
- [x] "Test isolation" subsection in `docs/topic--setup-and-workflow.md`.

## Decisions taken
- Ticket Q1: central bootstrap in `.along/scripts/test.py` + `tests/conftest.py` through `alongkit.testenv`, not
  per-test guards (D1). (default, operator may override)
- Ticket Q2: `along feedback clear --synthetic` with `--dry-run`, not a one-time migration (D3). (default, operator may override)
- `--synthetic` matches only `metadata.environment == "test"` plus the two observed fingerprints, never temp-looking
  `repo_name` values (protects real incidents from scratch repositories). (default, operator may override)
- Test config level per operator decision 2026-12-18: tests use `tests/along-home/` (`config.yaml` + git-ignored
  `.env`), always COPIED into the writable temp home by Order 16; this plan seeds nothing.
- `ses-1` audit entries: historical, no test change; guard kept. (default, operator may override)

## Do not
- Do not read, copy, stat or write the real `~/.along` anywhere in the runner or tests (settled decision 2).
- Do not delete the developer's existing incidents from code; cleanup is the operator's manual
  `along feedback clear --synthetic` run.
- Do not hand-edit or truncate `.along/diagnostics/hooks_audit.jsonl` or any projection (`ISSUES.md` etc.).
- Do not add readers of `.along/config.json` or new repo config keys.
- Do not edit existing assertions in `tests/test_feedback.py` or `tests/test_kb_search.py` to make them pass.
- Do not implement Order 10 work here (`TMP` redirection, `RunReport`, `hermetic.temp_dir`, sweep, `--clean-temp`).
- Do not touch `tests/along-home/` (Order 16).
