---
protocol: along
protocol_version: "4.9.1"
slug: unify-lifecycle-decisions
type: debt
status: done
completed: 2026-12-24
priority: high
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [gates, wrap, lifecycle]
blocked_by: []
related: [bug--wrap-force-commit-silent-fail, bug--start-stale-done-leftovers, bug--stop-hook-uncommitted-false-positives, bug--wrap-ignores-plan-approval, bug--gates-ack-approve-confusion]
plan_status: approved
---

# One shared module decides closed, dirty and approved for wrap, commit, start, Stop hook and gates

Each lifecycle entry point answers the same questions on its own: is this issue complete enough to close, which paths count as uncommitted leftovers, is the plan approved, does a bypass reason apply. When two entry points answer differently, the user sees one command accept a step and the next refuse it. Bugs of that shape filed on 2026-12-23 and 2026-12-24:

- `bug--start-stale-done-leftovers`: `along start` used a different closed-issue leftover rule than `along session list` and the Stop hook.
- `bug--stop-hook-uncommitted-false-positives`: the Stop hook charged closed issues and other sessions' edits as uncommitted work.
- `bug--wrap-ignores-plan-approval`: wrap and the plan gate disagreed on approval.
- `bug--gates-ack-approve-confusion`: gate acknowledgement and plan approval were confused.
- `bug--wrap-force-commit-silent-fail`: `wrap --force-reason` lifts wrap's completion check, but `along_commit.py`'s Issue Stub gate re-checks the same checklist without the reason and refuses the closing commit.

`closeout.done_leftovers` is a first shared rule (since `bug--start-stale-done-leftovers`); the rest is still spread out.

## Where the decisions live today (2026-12-24, to verify in the audit)
- Issue completion / stub: `alongkit/entities/stubs.py` (`is_issue_stub`, `validate_issue_completion`), called from `alongkit/lifecycle.py` (wrap), `scripts/along_commit.py` (pre-commit gate), `alongkit/commands/issue.py`, `alongkit/commands/lifecycle.py` (`_validate_plan_issue_not_stub`), `alongkit/commands/doctor.py`, `alongkit/drafts.py`.
- Plan approval: `alongkit/session.py` (`is_plan_approved`, `plan_approved_for_close`), `alongkit/hooks/predicates.py` (`_sets_plan_approved`).
- Leftovers / dirty: `alongkit/closeout.py` (`done_leftovers`), Stop hook, `along start`, `along session list`.
- Bypass reasons: `alongkit/bypass.py`, wrap and commit flags.

## Requirements
- REQ-1: An audit MUST list every place that decides issue completion, uncommitted leftovers, plan approval or bypass, with the rule each applies, and mark where two places differ.
- REQ-2: Each of the four decisions MUST have one function in one module that every entry point (wrap, commit, start, session list, Stop hook, PreToolUse gates, doctor) calls; no entry point re-implements the rule.
- REQ-3: A bypass granted at one step (e.g. `wrap --force-reason`) MUST be honoured by every later check of the same decision in that operation, and recorded once.
- REQ-4: A contract test per decision MUST run each entry point on the same fixture and assert they agree.

## Acceptance Criteria
- [x] Audit table in the plan (REQ-1)
- [x] Shared decision functions in place; callers switched (REQ-2, REQ-3)
- [x] Cross-entry-point agreement tests (REQ-4)
- [x] `docs/topic--runtime-hooks-and-gates.md` describes the shared decisions
- [x] Automated tests passing
