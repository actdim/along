---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-24
slug: unify-lifecycle-decisions
agent: claude-code
branch: main
commit: '20307750'
summary: 'alongkit.decisions facade: one answer per lifecycle decision (close route, completion, plan approval edit/session/close, uncommitted leftovers, one bypass grant per operation) used by wrap, issue done, commit, start, session close, Stop hook and gates; done closes only via wrap with a recorded approved plan, issue done needs --status superseded|duplicate|cancelled; start drops the slug-substring heuristic; contract tests; docs and ADR'
issues_advanced: []
issues_completed: [debt--unify-lifecycle-decisions]
decisions: [ADR-2026-12-24--done-is-a-wrap-delivery-with-shared-decisions]
files: [.along/ISSUES/debt--unify-lifecycle-decisions.md, .along/ISSUES/debt--unify-lifecycle-decisions/plan.md, .along/ISSUES/done/bug--kb-help-runs-search.md, docs/topic--cli-reference.md, docs/topic--domain-model.md, docs/topic--runtime-hooks-and-gates.md, docs/topic--session-lifecycle.md, scripts/along_commit.py, scripts/along_exec.py, scripts/alongkit/closeout.py, scripts/alongkit/commands/issue.py, scripts/alongkit/commands/lifecycle.py, scripts/alongkit/decisions.py, scripts/alongkit/drafts.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/lifecycle.py, scripts/alongkit/repochecks.py, skills/along-init/protocol-reference.md, tests/test_anti_silent_fallback.py, tests/test_error_handling_and_io.py, tests/test_issue_lifecycle.py, tests/test_issue_stub_validation.py, tests/test_lifecycle_decisions_contract.py, tests/test_session_records.py]
---

# Session: Unify lifecycle decisions

## Summary
alongkit.decisions facade: one answer per lifecycle decision (close route, completion, plan approval edit/session/close, uncommitted leftovers, one bypass grant per operation) used by wrap, issue done, commit, start, session close, Stop hook and gates; done closes only via wrap with a recorded approved plan, issue done needs --status superseded|duplicate|cancelled; start drops the slug-substring heuristic; contract tests; docs and ADR

## Decisions
- [ADR-2026-12-24--done-is-a-wrap-delivery-with-shared-decisions]

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |
| 6 | Step 6 | passed | 0 | yes |
| 7 | Step 7 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Research

#### Research: unify-lifecycle-decisions

The full audit table (REQ-1) lives in the issue plan (`.along/ISSUES/debt--unify-lifecycle-decisions/plan.md`, section "Audit"). Summary of facts the steps rely on:

- Completion: `entities/stubs.py` `validate_issue_completion` / `is_issue_stub` / `completion_waivable` / `forced_close_reason`; callers wrap (`lifecycle.py` ~2010), commit stub gate (`along_commit.py` ~350), `issue done` (`commands/issue.py` ~238), start (`commands/lifecycle.py` ~146), plan stub guard (~399), drafts, doctor (`audit_stub_issues`).
- Approval: `session.is_plan_approved` (edit, session-scoped), `session.plan_approved_for_close` (close, any session), Stop branch phase rule in `hooks/predicates.py` ~1538, forgery guards `_sets_plan_approved` / `_unlogged_plan_approvals` (keep).
- Leftovers: `closeout.closeout_status` is canonical; `along start` (`commands/lifecycle.py` ~164-260) reimplements claims + substring heuristic; Stop `check_uncommitted_wrap_before_stop` counts git-less completion tokens; `run_closeout` done-issue fallback skips `done_leftovers`; ledger paths joined with ctx in `done_issues_attribution` but binding_root in `_item`.
- Bypass: `bypass.guard/authorize/record`; wrap `_force_allowed` guards once per run; `issue done --force-reason` covers denials only.
- Statuses: CLOSED = done, superseded, cancelled, duplicate; DELIVERED = done.

### Execution Trace

#### Execution Trace: unify-lifecycle-decisions
- 2026-12-24T14:46:36Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-24T14:47:26Z step 1: pending -> in-progress
- 2026-12-24T14:51:12Z edit tests/test_lifecycle_decisions_contract.py (x3)
- 2026-12-24T14:52:27Z edit scripts/alongkit/decisions.py (x3)
- 2026-12-24T14:53:49Z edit tests/test_lifecycle_decisions_contract.py (x3)
- 2026-12-24T14:54:30Z step 1: in-progress -> passed
- 2026-12-24T14:54:43Z step 2: pending -> in-progress
- 2026-12-24T14:55:40Z edit scripts/alongkit/commands/issue.py (x4)
- 2026-12-24T14:56:02Z edit scripts/along_commit.py (x2)
- 2026-12-24T14:56:05Z edit scripts/alongkit/drafts.py
- 2026-12-24T14:56:22Z edit scripts/alongkit/commands/lifecycle.py (x3)
- 2026-12-24T14:58:49Z edit scripts/alongkit/lifecycle.py (x5)
- 2026-12-24T14:59:25Z edit tests/test_session_records.py (x3)
- 2026-12-24T14:59:38Z edit tests/test_issue_lifecycle.py (x2)
- 2026-12-24T14:59:54Z edit tests/test_error_handling_and_io.py
- 2026-12-24T14:59:58Z edit tests/test_issue_stub_validation.py
- 2026-12-24T15:05:09Z edit tests/test_session_records.py
- 2026-12-24T15:05:25Z edit scripts/alongkit/repochecks.py
- 2026-12-24T15:05:29Z edit scripts/along_exec.py
- 2026-12-24T15:05:42Z edit skills/along-init/protocol-reference.md
- 2026-12-24T15:06:43Z step 2: in-progress -> passed
- 2026-12-24T15:06:45Z step 3: pending -> in-progress
- 2026-12-24T15:07:08Z edit scripts/alongkit/lifecycle.py (x2)
- 2026-12-24T15:07:42Z edit scripts/alongkit/hooks/predicates.py (x3)
- 2026-12-24T15:08:40Z edit scripts/alongkit/commands/lifecycle.py (x2)
- 2026-12-24T15:09:28Z edit scripts/alongkit/closeout.py (x6)
- 2026-12-24T15:09:47Z edit scripts/alongkit/hooks/predicates.py (x2)
- 2026-12-24T15:10:36Z edit scripts/alongkit/commands/lifecycle.py (x3)
- 2026-12-24T15:10:47Z edit scripts/alongkit/decisions.py (x2)
- 2026-12-24T15:11:02Z step 3: in-progress -> passed
- 2026-12-24T15:11:12Z step 4: pending -> in-progress
- 2026-12-24T15:11:20Z denied [team_reviews_before_stop] : Turn Completion Rejected [gate: team-reviews-before-stop]: along-team steps [3] of 'unify-lifecycle-decisions' are passed without a review record (reviews/st...
- 2026-12-24T15:11:37Z step 3: passed -> in-progress
- 2026-12-24T15:11:44Z denied [test_before_stop] : Turn Completion Rejected [gate: test-before-stop]: Source files were modified in this session (scripts/alongkit/closeout.py, scripts/alongkit/hooks/predicate...
- 2026-12-24T15:14:56Z edit scripts/alongkit/lifecycle.py
- 2026-12-24T15:20:24Z step 3: in-progress -> passed
- 2026-12-24T15:20:30Z step 4: in-progress -> passed
- 2026-12-24T15:20:35Z step 5: pending -> in-progress
- 2026-12-24T15:20:48Z edit scripts/alongkit/lifecycle.py
- 2026-12-24T15:21:47Z edit scripts/alongkit/commands/issue.py (x3)
- 2026-12-24T15:22:03Z edit docs/topic--cli-reference.md (x2)
- 2026-12-24T15:22:34Z edit docs/topic--domain-model.md (x2)
- 2026-12-24T15:22:41Z edit docs/topic--session-lifecycle.md
- 2026-12-24T15:23:29Z edit docs/topic--runtime-hooks-and-gates.md (x3)
- 2026-12-24T15:24:07Z denied [test_before_stop] : Turn Completion Rejected [gate: test-before-stop]: Source files were modified in this session (scripts/alongkit/commands/issue.py), but automated tests have ...
- 2026-12-24T15:25:36Z edit tests/test_anti_silent_fallback.py
- 2026-12-24T15:28:42Z edit tests/test_lifecycle_decisions_contract.py (x2)
- 2026-12-24T15:32:56Z stop: 3 path(s) recorded by other sessions this turn were not counted
- 2026-12-24T15:34:45Z edit .along/ISSUES/done/bug--kb-help-runs-search.md
- 2026-12-24T15:40:39Z step 5: in-progress -> passed
- 2026-12-24T15:40:45Z step 6: pending -> passed
- 2026-12-24T15:40:51Z step 7: pending -> in-progress
- 2026-12-24T15:41:22Z plan recorded: revision 2 (along plan revise): decisions.py is a facade over the owning modules (stubs, session, closeout, bypass) instead of moving their logic; same behaviour, smaller diff
- 2026-12-24T15:49:01Z test pass (Pre-Commit Quality Gate)
- 2026-12-24T15:49:46Z edit .along/ISSUES/debt--unify-lifecycle-decisions.md
- 2026-12-24T15:49:53Z step 7: in-progress -> passed
- 2026-12-24T15:50:59Z edit .along/ISSUES/debt--unify-lifecycle-decisions/plan.md (x7)
- 2026-12-24T15:55:45Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - characterisation / contract tests

VERDICT: PASS

`tests/test_lifecycle_decisions_contract.py` runs each entry point on shared fixtures per decision. Against the current engine (with the `decisions` facade added) 9 tests pass (completion agreement wrap / commit gate / doctor, forced close honoured, scaffold not forceable, approved-ahead close, non-delivery close, start/edit approval agreement, plain leftover, bypass recorded once) and 7 fail exactly on the planned changes:
- close route: `issue done` without `--status`, `issue done --status done`;
- plan rule: wrap closes `done` with no plan / an unapproved plan when no blackboard exists;
- D3 (start substring heuristic), D5 (Stop hook counts git-less tokens), D7 (`done_issue_item` fallback).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [contract file run; expected failures listed above]
- Diff Scope Audit: EXECUTED (PASS) [new test file + alongkit/decisions.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-1 audit in plan, REQ-4 tests]
- Blast Radius: SKIPPED (no existing symbols modified)
- Documentation Parity: SKIPPED (no public interface changes yet)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - close route + issue completion

VERDICT: PASS

- `decisions.close_route` / `wrap_command`: `along issue done` requires `--status`, refuses `done` (exit 2) with the exact wrap command; non-delivery statuses close as before.
- `decisions.issue_completion` / `issue_stub` now used by wrap (`lifecycle.py`, imported as `decide` because `execute_wrap` has a `decisions` parameter), the commit stub gate (`along_commit.py`), `issue done`, `along start`, the plan stub guard and drafts. Doctor keeps `entities.audit_stub_issues` (the owner of the rule).
- Hints updated: `repochecks` (closed status outside done/), `along_exec.py` help, protocol reference.
- Tests whose intent was `issue done` mechanics now pass `--status cancelled|superseded`; the done-via-issue-done tests now assert the refusal.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [7 affected files; remaining contract failures belong to steps 3-4]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2 completion + close route]
- Blast Radius: DEGRADED (PASS) [static search of every caller of validate_issue_completion / is_issue_stub / issue done]
- Documentation Parity: EXECUTED (PASS) [protocol reference; topic docs in step 7]
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - plan_approval(purpose)

VERDICT: PASS

- `decisions.plan_approval` purposes: `edit` (PreToolUse + Stop mutation gate; the phase rule moved out of `predicates.check_mutation_authorization`), `session` (doc-manual lock, `along start`, `along plan status`), `close` (wrap, `closeout._item`).
- Wrap: `done` needs a recorded plan approved for close, with or without a blackboard; one check replaces the blackboard-only "unapproved plan" branch. Non-delivery closes keep the blackboard "no plan recorded" rule. Forced texts unchanged ("Wrapped without a recorded plan", "Wrapped with an unapproved plan (plan_status: X)").
- Tests: contract plan tests pass; test_lifecycle_wrap, test_session_records, test_parallel_closeout green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [187 tests in 6 files]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2 approval]
- Blast Radius: DEGRADED (PASS) [static search of is_plan_approved / plan_approved_for_close callers]
- Documentation Parity: SKIPPED (topic docs in step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - uncommitted_leftovers

VERDICT: PASS

- `decisions.uncommitted_leftovers(repo_root, target)` on one `closeout_status` snapshot: wrapped (done leftovers), others_dirty (in-progress issues), unattributed, own.
- D1: `done_issues_attribution` joins ledger and log `files:` paths with the binding root, like `_item`.
- D2/D3/D4: `along start` uses the shared claim set; the target's hierarchy owns its ledgers, entity files and projections; the `/<slug>` / `--<slug>` substring heuristic is gone.
- D5: the Stop hook counts a completion token of an open issue only when that issue has changed attributed paths.
- D7: `closeout.done_issue_item` takes a done issue's changed files from the snapshot's `wrapped` (closing-commit filter, live claims).
- Tests: contract leftover tests, test_start_guard, test_stop_hook_false_positives, test_parallel_closeout green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [187 tests in 6 files]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2 leftovers]
- Blast Radius: DEGRADED (PASS) [static search: closeout_status, done_issues_attribution, done_leftovers callers]
- Documentation Parity: SKIPPED (topic docs in step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Review: Step 5 - one bypass grant per operation

VERDICT: PASS

- `decisions.BypassGrant` / `bypass_for`: guard once, cached; `failed()` records the failure, `use()` authorises and records the bypass on first use only.
- `lifecycle.execute_wrap`: `_check_failed` / `_force_allowed` read one grant, so a wrap forcing several checks (criteria, plan, denials) records one `wrap-checks` bypass (REQ-3).
- `along issue done` (superseded with open denials) uses the same grant API.
- Tests: `TestBypassOnce` (one `wrap-checks` row), test_anti_silent_fallback (issue done force after the user's reply) green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_anti_silent_fallback, test_issue_lifecycle, contract: 101 tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: DEGRADED (PASS) [static search: bypass.guard callers]
- Documentation Parity: EXECUTED (PASS) [topic--runtime-hooks-and-gates 2.8a]
- Clean Typography: EXECUTED (PASS)

### Review step-6

#### Review: Step 6 - contract tests and full suite

VERDICT: PASS

- `tests/test_lifecycle_decisions_contract.py`: close route, completion, plan approval, leftovers (D3, D5, D7) and bypass-once agreement across entry points; all pass (fixture renamed `_ContractFixture`, no duplicate helper name across engines).
- Existing tests adjusted only where `issue done` closing as `done` is now refused by design (`--status cancelled|superseded`); assertions unchanged otherwise.
- `.along/PROTOCOL.md` re-rendered from `skills/along-init/protocol-reference.md` (`along update --local-only`).
- Full suite: pytest 2938 passed, 0 failed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [full suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-4]
- Blast Radius: DEGRADED (PASS) [static search]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)

### Review step-7

#### Review: Step 7 - docs, ADR, suite, commit

VERDICT: PASS

- Docs: `topic--runtime-hooks-and-gates.md` new section 2.8a "Shared Lifecycle Decisions" (table of the four decisions and their entry points) plus the close-plan and completion-token notes; `topic--cli-reference.md` (`issue done` needs `--status`, refuses `done`), `topic--domain-model.md`, `topic--session-lifecycle.md`.
- ADR-2026-12-24--done-is-a-wrap-delivery-with-shared-decisions recorded via `along decision create`.
- Plan revision 2 records the facade deviation.
- `.along/PROTOCOL.md` re-rendered; full suite: 2946 passed, 1 failed (`test_affected_mode_runs_subset_for_changed_test_and_probe`, passes alone: nested run over the live tree under parallel load).
- Commit 20307750 pushed (pre-commit gates passed).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [full suite; one load-sensitive test passes in isolation]
- Diff Scope Audit: EXECUTED (PASS) [30 files, explicit paths]
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-4]
- Blast Radius: DEGRADED (PASS) [static search]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS) [along sanitize]
