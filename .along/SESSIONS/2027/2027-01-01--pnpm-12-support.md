---
protocol: along
protocol_version: "4.9.1"
date: 2027-01-01
slug: pnpm-12-support
agent: claude-code
branch: main
commit: 1d00bdd6
summary: 'pnpm 12 is supported: a clean dashboard install works (allowBuilds, engines.pnpm >=12), dev mode starts the pnpm found on PATH, CI uses pnpm 12, a settings-only pnpm-workspace.yaml is no monorepo root, and doctor finds packages installed globally by pnpm 12'
issues_advanced: []
issues_completed: [task--pnpm-12-support]
decisions: []
files: [.github/workflows/tests.yml, dashboard/app.py, docs/topic--architecture.md, packages/dashboard-ui/docs/topic--setup-and-workflow.md, packages/dashboard-ui/package.json, packages/dashboard-ui/pnpm-workspace.yaml, scripts/alongkit/hooks/predicates.py, scripts/alongkit/repo.py, scripts/alongkit/rules.py, scripts/alongkit/runtime_inventory.py, tests/test_dashboard_dev_mode.py, tests/test_doctor_runtimes.py, tests/test_rules.py, tests/test_subproject_model.py, tests/test_worktree.py]
---

# Session: Pnpm 12 support

## Summary
pnpm 12 is supported: a clean dashboard install works (allowBuilds, engines.pnpm >=12), dev mode starts the pnpm found on PATH, CI uses pnpm 12, a settings-only pnpm-workspace.yaml is no monorepo root, and doctor finds packages installed globally by pnpm 12

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: pnpm-12-support
- 2026-12-31T16:41:51Z plan recorded: revision 2 (ExitPlanMode)
- 2026-12-31T16:41:51Z phase: planning -> execution
- 2026-12-31T16:41:51Z plan approved (ExitPlanMode) approved_via: exit-plan-mode, plan_sha256: 527f81a931ce
- 2026-12-31T16:43:01Z edit packages/dashboard-ui/pnpm-workspace.yaml
- 2026-12-31T16:43:04Z edit packages/dashboard-ui/package.json
- 2026-12-31T16:43:07Z edit .github/workflows/tests.yml
- 2026-12-31T16:43:13Z edit dashboard/app.py (x2)
- 2026-12-31T16:43:19Z edit scripts/alongkit/repo.py (x2)
- 2026-12-31T16:43:22Z edit scripts/alongkit/rules.py
- 2026-12-31T16:43:25Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-31T16:43:31Z edit scripts/alongkit/runtime_inventory.py (x2)
- 2026-12-31T16:43:34Z edit tests/test_subproject_model.py
- 2026-12-31T16:43:37Z edit tests/test_rules.py
- 2026-12-31T16:43:40Z edit tests/test_doctor_runtimes.py
- 2026-12-31T16:43:43Z edit tests/test_worktree.py
- 2026-12-31T16:43:49Z edit packages/dashboard-ui/docs/topic--setup-and-workflow.md (x2)
- 2026-12-31T16:43:52Z edit docs/topic--architecture.md
- 2026-12-31T16:45:03Z edit tests/test_dashboard_dev_mode.py
