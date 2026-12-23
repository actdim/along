---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: ci-job-selection
agent: claude-code
branch: main
commit: 297eda08
summary: 'Tests jobs run only when selected: [ci: <names>] marker in the head commit (push and PR, none without it) or the workflow_dispatch jobs input; select job gates the four jobs; release list without docker; VS Code gh tasks'
issues_advanced: []
issues_completed: [feat--ci-job-selection]
decisions: []
files: [.along/GLOSSARY.md, .along/ISSUES/bug--redactor-sk-word-in-slug/plan.md, .along/ISSUES/debt--release-ci-precondition-skipped-jobs.md, .along/ISSUES/feat--ci-job-selection.md, .along/ISSUES/feat--ci-job-selection/plan.md, .github/workflows/tests.yml, .vscode/tasks.json, docs/topic--setup-and-workflow.md]
---

# Session: Ci job selection

## Summary
Tests jobs run only when selected: [ci: <names>] marker in the head commit (push and PR, none without it) or the workflow_dispatch jobs input; select job gates the four jobs; release list without docker; VS Code gh tasks

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: ci-job-selection
- 2026-12-23T17:09:34Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T17:10:21Z edit .github/workflows/tests.yml (x4)
- 2026-12-23T17:10:31Z edit .vscode/tasks.json
- 2026-12-23T17:10:52Z edit docs/topic--setup-and-workflow.md
- 2026-12-23T17:15:32Z edit .along/ISSUES/bug--redactor-sk-word-in-slug/plan.md (x5)
- 2026-12-23T17:16:50Z test FAIL (along test)
- 2026-12-23T17:22:10Z edit .github/workflows/tests.yml
- 2026-12-23T17:22:13Z edit docs/topic--setup-and-workflow.md
- 2026-12-23T17:22:16Z edit .vscode/tasks.json
- 2026-12-23T17:22:22Z edit .along/ISSUES/debt--release-ci-precondition-skipped-jobs.md (x2)
- 2026-12-23T17:22:30Z edit .along/ISSUES/feat--ci-job-selection/plan.md
- 2026-12-23T17:22:50Z plan recorded: revision 2 (along plan revise): Release list without docker (user decision); concurrency group per event
- 2026-12-23T17:28:06Z test FAIL (along test)
- 2026-12-23T17:33:34Z test pass (Pre-Commit Quality Gate)
- 2026-12-23T17:34:35Z edit .along/ISSUES/feat--ci-job-selection.md
- 2026-12-23T17:34:57Z edit .along/GLOSSARY.md
