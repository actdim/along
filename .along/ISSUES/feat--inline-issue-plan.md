---
protocol: along
protocol_version: "4.9.1"
slug: inline-issue-plan
type: feat
status: open
priority: medium
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [plan, lifecycle]
blocked_by: []
related: [debt--unify-lifecycle-decisions]
---

# A plan may live inline in the issue ticket instead of a separate plan.md

## Problem
`debt--unify-lifecycle-decisions` makes a recorded, approved plan mandatory for every `done` close, small tickets included. Today a plan is recorded only as `.along/ISSUES/<key>/plan.md` (`session.issue_plan_file`, `plan_recorded`, `is_scaffold_plan`). For a one-step ticket a separate file and folder is friction; the plan could be a section of the ticket itself.

## Requirements
- REQ-1: A ticket MAY carry its plan as a `## Plan` section; `plan_recorded`, `read_plan`, `issue_plan_state` and `plan_approved_for_close` MUST treat that section as the plan when no `plan.md` exists.
- REQ-2: When both a `## Plan` section and `plan.md` exist, the commands MUST refuse with a message naming both, instead of picking one silently.
- REQ-3: `along plan draft` and `along plan approve` MUST work on an inline plan; approval stays an approval event (ADR-2026-10-23--issue-plans-approved-ahead), never the ticket text.
- REQ-4: The plan-scope parser (`planscope.plan_paths`), the scaffold detector and the living-plan checklist check in wrap MUST read the inline plan the same way as `plan.md`.
- REQ-5: Editing the `## Plan` section of a ticket whose plan is approved MUST be treated like editing an approved `plan.md` (re-approval rules unchanged).

## Acceptance Criteria
- [ ] Inline `## Plan` recognised by plan recorded / read / state / close-approval
- [ ] Conflict between inline plan and `plan.md` refused with a clear message
- [ ] `plan draft` / `plan approve` / plan scope / wrap checklist work on inline plans
- [ ] `docs/topic--runtime-hooks-and-gates.md` and `docs/topic--domain-model.md` describe the inline plan
- [ ] Automated tests passing
