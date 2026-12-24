# Plan: Skip living-plan unchecked checklist gate when wrap keeps issue open

Execution Mode: Direct
Touches: `scripts/alongkit/lifecycle.py`, `tests/test_lifecycle_wrap.py`, `tests/test_session_wrap_partial.py`

## Problem & Root Cause (verified in code)
- In `scripts/alongkit/lifecycle.py:1810-1812`, `wrap --keep-open` and `--phase` set `keep_open = True` and `status = "in-progress"`.
- In the same function, `denial_blockers` (`1892-1893`) and `entities.validate_issue_completion` (`1938`) check `status in entities.DELIVERED_ISSUE_STATUSES` (`("done",)`), so partial wraps and non-delivered close statuses do not require every checklist item to be ticked.
- At `scripts/alongkit/lifecycle.py:1956`, the living-plan check writes `if has_blackboard:` without checking `status in entities.DELIVERED_ISSUE_STATUSES`. Any session with a blackboard (created by `along start`) and remaining `- [ ]` items in `plan.md` fails `along wrap --keep-open` with exit code `2`.
- `tests/test_session_wrap_partial.py` never creates a blackboard and uses a plan without checkboxes, so this path was untested. `tests/test_lifecycle_wrap.py:761-790` covers only `status="done"`.

## Design
- Guard the living-plan checklist block at `scripts/alongkit/lifecycle.py:1956` identically to lines `1893` and `1938`:
  ```python
  if has_blackboard and status in entities.DELIVERED_ISSUE_STATUSES:
  ```
- This keeps `--keep-open` / `--phase` (status `"in-progress"`) and non-delivered close statuses (`cancelled`, `superseded`, `duplicate`) aligned across all three completion checks, while preserving strict rejection when wrapping as `done` unless `--force-reason` is passed.
- Do not change `session.completion_problems` (`role-based` step discipline) or `validate_issue_completion` (`done`).

## Steps

### Step 1: Fix `lifecycle.execute_wrap` guard
**File**: `scripts/alongkit/lifecycle.py`
- Update line `1956` only, the `if has_blackboard:` that directly precedes `plan_text = session.read_plan(repo_root, clean_slug)` (comment `# Verify that living plan checklist items are completed`): change it to `if has_blackboard and status in entities.DELIVERED_ISSUE_STATUSES:`.
- Leave the other `if has_blackboard:` at line `1905` (`session.unrecorded_files` check) unchanged: unknown blackboard files must block every wrap, partial or not.

### Step 2: Add hermetic regression tests
**Files**: `tests/test_lifecycle_wrap.py`, `tests/test_session_wrap_partial.py`
- In `tests/test_lifecycle_wrap.py` (right after `test_24_wrap_aborts_on_uncompleted_plan_checklist`):
  - Add a test proving `lifecycle.execute_wrap(..., keep_open=True, no_verify=True, decisions=[])` succeeds (exit `0`) when a recorded session plan contains `- [ ] Step A`, keeps `plan.md` `- [ ] Step A` intact, and keeps the issue `in-progress`.
  - Also assert non-delivered closing status (e.g. `status="cancelled"`) with unchecked plan items succeeds without `--force-reason`, while `status="done"` still returns `2` (`test_24` stays green).
- In `tests/test_session_wrap_partial.py`:
  - Add a hermetic test that isolates host state with the existing helper `hermetic.along_home(self)` (patches `os.environ["ALONG_HOME"]`, inherited by the `subprocess.run` in `_run`; no hand-rolled `env` override). Then run `along start <slug>` in the fixture, write unchecked `- [ ]` items into `plan.md`, and run `session wrap <slug> --keep-open ...` and `--phase ...`, proving CLI end-to-end exit `0`.
  - The fixture stays a non-git temp dir: `along start` already works there (`tests/test_entity_lifecycle_cli.py::test_along_start_orchestrator` uses the non-git `hermetic.make_repo_fixture`). No `git init`.
  - Pass the same test-gate bypass as the existing tests in this file (`-n --reason "..."` plus `--no-commit`) so only the plan-checklist gate is under test.
  - Follow `tests/test_zz_hermetic_suite.py` rules (no new `shutil.rmtree(..., ignore_errors=True)` calls; unique test helper names per `tests/test_alongkit.py`).

### Step 3: Verify, wrap, commit (push only on operator's yes)
- Targeted checks first (do not pre-run full suite before `along wrap`):
  - `python .along/scripts/test.py tests/test_lifecycle_wrap.py tests/test_session_wrap_partial.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` (no `ALONG_TEST_MODE=affected`: with explicit test files it does not pick the set and would only mislabel the recorded run as `affected`)
  - `python scripts/along_kb_sync.py --check`
  - `python scripts/along_exec.py lint`
  - `python scripts/along_exec.py sanitize`
- Update `bug--wrap-keep-open-plan-checklist.md` AC checkboxes (`[x]`) and plan checkboxes (`[x]`), run single full-suite gate via `python scripts/along_exec.py wrap wrap-keep-open-plan-checklist --summary "Gate living-plan unchecked checklist validation on DELIVERED_ISSUE_STATUSES so partial --keep-open/--phase wraps succeed." --no-decisions --no-commit`, then `python scripts/along_exec.py commit -a -i wrap-keep-open-plan-checklist -m "fix(wrap): skip living-plan checklist gate on non-delivered wraps (refs #wrap-keep-open-plan-checklist)"` (no `-p`).
- Push is a separate step: ask the operator, and run `git push` only after an explicit yes. Approving this plan does not approve the push.

## Verification Plan
- [x] `python .along/scripts/test.py tests/test_lifecycle_wrap.py tests/test_session_wrap_partial.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` passes
- [x] `python scripts/along_exec.py lint` and `python scripts/along_exec.py sanitize` pass
- [x] `python scripts/along_exec.py wrap wrap-keep-open-plan-checklist ...` full suite passes and closes issue in `done/`

## Do not
- Do not change `status="done"` rejection on unchecked `plan.md` items.
- Do not weaken `session.completion_problems` for `role-based` step reviews. Known, out of scope: under `--keep-open` it still blocks a role-based blackboard with unfinished steps (`lifecycle.py:1852`); if that shows up as a false positive in multi-phase runs, file a separate issue.
- Do not pop Order 22 stash inside this bugfix session; coordinator restores and completes Order 22 after push.
