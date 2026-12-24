---
protocol: along
protocol_version: "4.9.1"
slug: stop-hook-uncommitted-false-positives
type: bug
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [hooks, gates]
blocked_by: []
related: [bug--stop-hook-shadow-list-scope, bug--wrapped-work-left-uncommitted]
plan_status: approved
---

# Stop hook flags closed issues and other sessions' edits as uncommitted work

Observed 2026-12-23 in a read-only session (no edits made): the Stop hook (shadow) reported two false positives.

1. `17 other session issue(s) have uncommitted attributed files`, while `git status` showed 5 changed paths and `along session list` attributed 3 of them to one issue (`feat--ci-job-selection`), 2 unattributed.
   Cause: `check_uncommitted_wrap_before_stop` (`scripts/alongkit/hooks/predicates.py`) marks a closed issue dirty when ANY path from its historical attribution is currently changed. `closeout.done_issues_attribution` builds that attribution from old session logs, so shared paths revive long-closed issues: `docs/topic--setup-and-workflow.md` appears in session logs of 36 issues, the projection `.along/ISSUES.md` in 27, `.github/workflows/tests.yml` in 3. The work was committed long ago; the current change belongs to someone else.
2. `PLAN_REQUIRED ... this turn changed docs/topic--setup-and-workflow.md` in a turn that changed nothing. The edit came from another session (`claude--3acad23d...`, bound to `feat--ci-job-selection`). The foreign-write filter in `check_plan_approval` only drops paths found in other sessions' `turn_writes` / `prev_turn_writes` for this turn window, so a path dirtied by another session earlier (still dirty, not written this turn) is charged to this turn.

## Requirements
- REQ-1: `check_uncommitted_wrap_before_stop` MUST NOT count a closed issue as dirty when its attributed path was committed after (or by) that issue's closing commit and changed again later.
- REQ-2: Projection files (`ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md`, `docs/INDEX.md`) MUST NOT count toward any issue's uncommitted attribution.
- REQ-3: The Stop-time `require-plan-approval` check MUST NOT charge a path to this turn when the path was already dirty with identical content at the turn start (or is attributed to another live session) and this session recorded no write to it.
- REQ-4: The "other session issues" count MUST match what `along session list` reports for the same working tree.

## Acceptance Criteria
- [x] Regression test: closed issue whose session log names a shared doc, doc changed later by another session -> not reported (REQ-1). Evidence: `tests/test_stop_hook_false_positives.py` `TestClosedIssueLeftovers` (committed after closing; committed in the closing commit; two controls that still warn).
- [x] Regression test: dirty `.along/ISSUES.md` alone -> no issue reported (REQ-2). Evidence: `TestProjectionsExcluded`.
- [x] Regression test: path dirty before the turn, unchanged during it, no write by this session -> no PLAN_REQUIRED at Stop (REQ-3). Evidence: `TestStopPlanGateForeignPaths` (staging only; path attributed to another live session; control: an unowned change is still held). Root cause: the turn snapshot compared the git status code with the content hash, so a file another session staged counted as changed; and another session's writes older than its previous turn rotated out of `turn_writes`.
- [x] Regression test: count in the Stop message equals `along session list` attribution (REQ-4). Evidence: `TestOtherSessionsCount` (the warning uses `closeout_status()["repository"]["wrapped"]`).
- [x] Automated tests passing. Evidence: the 6 regression tests fail on HEAD code and pass with the fix; full suite in the commit gate.
