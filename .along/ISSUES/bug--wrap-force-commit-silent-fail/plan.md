# Plan: a forced wrap past unchecked criteria can commit

Issue: `bug--wrap-force-commit-silent-fail`.
Execution Mode: Direct (wrap close-out and the commit stub check; 4 source/test files plus one doc; no engine refactor. The wider unification is `debt--unify-lifecycle-decisions`).

## 1. Facts (2026-12-24)
- `lifecycle.execute_wrap` (`scripts/alongkit/lifecycle.py:2007-2022`): on a delivered status, `entities.validate_issue_completion` failures are waived by `--force-reason`; the reason goes to `forced` (blackboard / session log), not to the issue file.
- Closing the issue sets `{"status", "updated", "completed"}` via `frontmatter.update` (`lifecycle.py:2207-2212`).
- `_auto_commit_wrapped_work` runs `along_commit.py`; with commit gates on, its Issue Stub gate (`along_commit.py:350-379`) runs `validate_issue_completion(content, "done")` on staged `ISSUES/done/*.md` and aborts on unchecked items.
- `validate_issue_completion` (`alongkit/entities/stubs.py:87`) returns stub reasons, missing/empty Acceptance Criteria, "no completed item", and "Found N uncompleted checklist item(s)".
- Other callers: `commands/issue.py:239` (`issue done`, no force path for completion), `entities/stubs.py:139` (`audit_stub_issues`, used by doctor).
- `tests/test_lifecycle_wrap.py` `test_23` forces past unchecked items with `no_verify=True`, so the commit gate never runs there.

## 2. Steps
1. `entities/stubs.py`: `validate_issue_completion` reads front matter; when `forced_close` is a non-empty string, it drops only the "uncompleted checklist item(s)" reason. Stub, missing-section, empty-section and "no completed item" reasons stay. Export a helper `completion_waivable(reasons) -> bool` (true when every reason is the unchecked-items one) so wrap can tell what force may cover.
2. `lifecycle.execute_wrap`:
   - before any write, if completion fails and `--force-reason` is given but `completion_waivable` is false, refuse (exit 2) with the non-waivable reasons;
   - when completion was forced, add `forced_close: "<reason>"` to the close-out front-matter updates (placed after `completed`).
3. `along_commit.py`: no change; it calls the same function, so the record is honoured there and in `audit_stub_issues` (doctor).
4. Tests (`tests/test_lifecycle_wrap.py`, new class; fixture repo with git):
   - forced wrap past one unchecked criterion, commit gates on: exit 0, a new commit exists, `ISSUES/done/<key>.md` has `forced_close` with the reason;
   - `validate_issue_completion`: done issue with unchecked items and no record fails; with the record passes; scaffold stub with the record still fails;
   - wrap `--force-reason` on a scaffold-stub issue: exit 2, issue file not moved;
   - commit refusal path: stub an `along_commit.py` failure (or stage a violating file) and assert wrap returns non-zero and prints `auto-commit failed`.
   If running the real commit gates in the fixture is too slow or pulls the test runner, call `_auto_commit_wrapped_work` against a fixture whose verify policy skips tests, and say so in the test docstring.
5. `docs/topic--domain-model.md`: add `forced_close` to the issue front-matter example (optional field) and to the Completion Validation bullets.

## 3. Verification
- New tests green; `tests/test_lifecycle_wrap.py`, `tests/test_wrap_atomicity.py`, `tests/test_anti_silent_fallback.py` green.
- Full suite `python .along/scripts/test.py` green, run with no edits during the run.

## 4. Risks
- `forced_close` is a new front-matter key: check `entities/validation.py` and doctor do not flag unknown keys; if they do, register it.
- Existing done issues closed with `-n` keep unchecked items without the record; `audit_stub_issues` already reports them and that does not change.
