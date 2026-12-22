---
protocol: along
protocol_version: "4.4.9"
slug: field-report-fixes
type: task
status: done
completed: 2026-10-11
priority: high
created: 2026-10-11
updated: 2026-10-11
agent: claude-code
tags: [gates, umbrella]
milestone: v4.5.0-multi-user-merge-automation
blocked_by: []
related: []
---

# Fix field-reported gate and entity defects (2026-10-11)

Umbrella for the field report of 2026-10-11 (workspace with a nested subproject) and the
gate-friction principles agreed with the user in the same session. Child issues carry
`parent: task--field-report-fixes`.

## Children

- bug--cross-context-parent-dangling
- bug--test-gate-no-tests-policy
- bug--wrap-not-transactional
- bug--subproject-boundary-cwd-context
- bug--plan-approval-self-and-lost
- bug--cli-safety-redirect-false-positive
- bug--stop-hook-shadow-list-scope
- debt--agents-md-budget-project-specifics
- feat--gate-friction-and-bypass-accountability

## Acceptance Criteria
- [x] All children done (evidence: all 9 children listed above are in .along/ISSUES/done/ with `status: done`; commit e563883d)
- [x] Automated tests passing (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed; child tests include tests/test_subproject_and_team_gates.py::test_root_umbrella_edit_is_independent_of_cwd and tests/test_gate_friction.py)
