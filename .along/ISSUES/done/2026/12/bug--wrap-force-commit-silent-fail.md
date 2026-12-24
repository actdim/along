---
protocol: along
protocol_version: "4.9.1"
slug: wrap-force-commit-silent-fail
type: bug
status: done
completed: 2026-12-24
priority: medium
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [wrap, gates]
blocked_by: []
related: [bug--dockerfile-version-check-fails, debt--unify-lifecycle-decisions]
plan_status: approved
---

# along wrap --force-reason past unchecked criteria cannot commit: the commit stub gate re-checks them without the reason

Seen on 2026-12-24 closing `bug--dockerfile-version-check-fails`. The issue had two unchecked acceptance criteria, so plain `along wrap` refused (as designed). With the user's approval it was rerun as `along wrap <slug> --summary "..." --no-decisions --force-reason "..."`:

- wrap moved the issue to `ISSUES/done/`, wrote the session log and the HISTORY line, synced `ISSUES.md`, and started its closing commit (`Staging specified paths: ...`);
- no commit was created, and the closing files were left uncommitted in the working tree.

Correction (2026-12-24, after reading the code): the first report said wrap exited 0 and printed no error. That came from the caller's `... 2>&1 | tail -15`: the 0 was `tail`'s exit code, and wrap's error lines (stderr, unbuffered, written before the buffered stdout) fell outside the last 15 lines. `_auto_commit_wrapped_work` (`scripts/alongkit/lifecycle.py`) does print the commit refusal and returns its non-zero code; `execute_wrap` then prints `Wrap updated entity state ... but auto-commit failed` and returns it.

The real defect: `--force-reason` lifts wrap's own completion check (`entities.validate_issue_completion`, `lifecycle.py:2009`), and the reason is recorded only in the blackboard / session log. The closing commit runs `along_commit.py`, whose Issue Stub gate (`along_commit.py:350-379`) calls the same `validate_issue_completion` on `ISSUES/done/<key>.md`, sees the same unchecked `- [ ]` items, knows nothing of the reason, and aborts. So a forced wrap past unchecked criteria can never commit, and it leaves the issue moved to `done/` with nothing committed. `tests/test_lifecycle_wrap.py` (`test_23`) does not catch it because it wraps with `no_verify=True`, which skips the commit gates.

Running the commit by hand showed the same refusal; it was committed (64f25bfd) after rewriting the two unchecked items as plain notes.

## Requirements
- REQ-1: A wrap that forces past unchecked acceptance criteria MUST record the reason in the closed issue's front matter, and the commit-time Issue Stub gate MUST accept unchecked criteria on a done issue that carries that record, so the closing commit succeeds without `-n`.
- REQ-2: The record MUST waive only unchecked checklist items; scaffold placeholders, a missing `## Acceptance Criteria` section or a section with no items still fail the commit gate, and wrap MUST refuse `--force-reason` for those before it changes any file.
- REQ-3: When wrap's closing commit fails, wrap MUST keep returning non-zero and printing the refusal (already true; covered by a test).

## Acceptance Criteria
- [x] Test: forced wrap past an unchecked criterion, with commit gates on (no `no_verify`), creates the closing commit and the done issue records the reason
- [x] Test: the commit gate still refuses a done issue with unchecked items and no record, and one that is a scaffold stub even with the record (asserted on `validate_issue_completion`, the function the gate calls)
- [x] Test: wrap with `--force-reason` on a scaffold-stub issue refuses before moving any file
- [x] Test: a refused wrap commit yields a non-zero exit and the refusal text
- [x] `docs/topic--domain-model.md` documents the new front-matter field
- [x] Automated tests passing

## Outcome (2026-12-24)
- `entities.validate_issue_completion` drops the unchecked-items reason when the issue carries `forced_close: "<reason>"`; `completion_waivable()` tells whether force can cover a failure. The commit Issue Stub gate and `along doctor issues` use the same function, so they now agree with wrap.
- `execute_wrap` refuses `--force-reason` before any write when the failure is more than unchecked items, and writes `forced_close` next to `completed` when it forces past them.
- Tests: `tests/test_lifecycle_wrap.py` `TestForcedWrapCommits` (4 tests). The first runs a real git commit through `along_commit.py` with gates on. Full suite: 2931 passed, 24 skipped.
- REQ-3 needed no code change: wrap already returned the commit's non-zero code; the first report's "exit 0" came from the caller's `| tail`.
