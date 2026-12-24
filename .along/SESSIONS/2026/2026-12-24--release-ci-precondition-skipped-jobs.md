---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-24
slug: release-ci-precondition-skipped-jobs
agent: claude-code
branch: main
commit: c7268430
summary: 'Release CI precondition judges release jobs (release.ci_jobs: python, dashboard-ui), skipped = not run; without ci_jobs an all-skipped run is not green'
issues_advanced: []
issues_completed: [debt--release-ci-precondition-skipped-jobs]
decisions: []
files: [.along/ISSUES/debt--release-ci-precondition-skipped-jobs.md, .along/config.yaml, config/along-repo-config.example.yaml, config/along-repo-config.schema.json, docs/topic--setup-and-workflow.md, scripts/along_version_bump.py, scripts/alongkit/repoconfig.py, tests/test_release_ci_check.py]
---

# Session: Release ci precondition skipped jobs

## Summary
Release CI precondition judges release jobs (release.ci_jobs: python, dashboard-ui), skipped = not run; without ci_jobs an all-skipped run is not green

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: release-ci-precondition-skipped-jobs
- 2026-12-24T00:12:23Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-24T00:12:37Z edit scripts/alongkit/repoconfig.py (x2)
- 2026-12-24T00:13:52Z edit scripts/along_version_bump.py (x6)
- 2026-12-24T00:13:56Z edit .along/config.yaml
- 2026-12-24T00:15:37Z edit tests/test_release_ci_check.py
- 2026-12-24T00:16:13Z edit config/along-repo-config.example.yaml
- 2026-12-24T00:16:17Z edit config/along-repo-config.schema.json
- 2026-12-24T00:16:35Z edit scripts/along_version_bump.py (x2)
- 2026-12-24T00:16:38Z edit tests/test_release_ci_check.py
- 2026-12-24T00:17:00Z plan recorded: revision 2 (along plan revise): schema and example config must carry the new key; gating jobs excluded from the all-skipped guard; real gh check results
- 2026-12-24T00:17:24Z edit docs/topic--setup-and-workflow.md
- 2026-12-24T00:17:40Z edit .along/ISSUES/debt--release-ci-precondition-skipped-jobs.md
- 2026-12-24T00:23:06Z test pass (Pre-Commit Quality Gate)
