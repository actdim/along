---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-22
slug: shared-checkout-branch-guard
agent: claude-code
branch: main
commit: 26be343f
summary: New gates head-switch-protection (asks/denies branch switches of the shared checkout from agent shells; worktrees exempt) and head-switch-drift (along start records the branch; along commit and commit-msg refuse a commit on another branch; Stop warns). Protocol core and docs updated, 37 gates.
issues_advanced: []
issues_completed: [feat--shared-checkout-branch-guard]
decisions: []
files: [.along/ISSUES/bug--doctor-git-budget-test-timing.md, .along/ISSUES/bug--doctor-git-budget-test-timing/plan.md, .along/ISSUES/bug--otlp-endpoint-env-resolution.md, .along/ISSUES/bug--otlp-endpoint-env-resolution/plan.md, .along/ISSUES/feat--shared-checkout-branch-guard.md, .along/ISSUES/feat--shared-checkout-branch-guard/plan.md, .along/MILESTONES/v5.0.0-agent-run-protocol-and-observability.md, .along/MILESTONES/v5.1.0-language-ecosystem-expansion.md, .along/VISION.md, README.md, docs/topic--declarative-gates-and-traceability.md, docs/topic--runtime-hooks-and-gates.md, scripts/along_commit.py, scripts/alongkit/commands/lifecycle.py, scripts/alongkit/gitgates.py, scripts/alongkit/hooks/config.py, scripts/alongkit/hooks/default_gates.yaml, scripts/alongkit/hooks/headswitch.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/session.py, skills/along-init/protocol-reference.md, skills/along-init/protocol.md, tests/test_head_switch_gate.py]
---

# Session: Shared checkout branch guard

## Summary
New gates head-switch-protection (asks/denies branch switches of the shared checkout from agent shells; worktrees exempt) and head-switch-drift (along start records the branch; along commit and commit-msg refuse a commit on another branch; Stop warns). Protocol core and docs updated, 37 gates.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: shared-checkout-branch-guard
- 2026-12-21T00:46:02Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-21T00:48:26Z edit scripts/alongkit/hooks/headswitch.py
- 2026-12-21T00:48:50Z edit scripts/alongkit/hooks/predicates.py (x2)
- 2026-12-21T00:48:58Z edit scripts/alongkit/hooks/default_gates.yaml
- 2026-12-21T00:49:23Z edit scripts/alongkit/session.py (x2)
- 2026-12-21T00:49:25Z edit scripts/alongkit/commands/lifecycle.py
- 2026-12-21T00:49:53Z edit scripts/along_commit.py
- 2026-12-21T00:50:02Z edit scripts/alongkit/gitgates.py
- 2026-12-21T00:50:58Z edit tests/test_head_switch_gate.py
- 2026-12-21T00:53:04Z edit skills/along-init/protocol.md (x9)
- 2026-12-21T00:53:19Z edit skills/along-init/protocol-reference.md
- 2026-12-21T00:54:53Z edit docs/topic--runtime-hooks-and-gates.md (x3)
- 2026-12-21T00:55:19Z edit docs/topic--declarative-gates-and-traceability.md (x2)
- 2026-12-21T00:56:23Z edit README.md
- 2026-12-21T00:56:27Z edit .along/VISION.md
- 2026-12-21T00:56:30Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-21T00:56:39Z edit .along/ISSUES/feat--shared-checkout-branch-guard/plan.md
- 2026-12-21T01:02:41Z edit scripts/alongkit/hooks/default_gates.yaml
- 2026-12-21T01:02:44Z edit scripts/alongkit/hooks/config.py
- 2026-12-21T01:05:40Z edit .along/ISSUES/feat--shared-checkout-branch-guard/plan.md
- 2026-12-21T01:06:26Z edit .along/ISSUES/feat--shared-checkout-branch-guard.md
- 2026-12-21T01:12:38Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-21T01:17:22Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-21T01:18:03Z edit .along/ISSUES/bug--doctor-git-budget-test-timing.md
- 2026-12-21T01:20:40Z edit .along/MILESTONES/v5.0.0-agent-run-protocol-and-observability.md
- 2026-12-21T01:20:49Z edit .along/MILESTONES/v5.1.0-language-ecosystem-expansion.md
- 2026-12-21T01:24:44Z denied [test_before_stop] : Turn Completion Rejected [gate: test-before-stop]: Source files were modified in this session (scripts/alongkit/hooks/default_gates.yaml, scripts/alongkit/ho...
- 2026-12-21T01:29:07Z test FAIL (along test)
- 2026-12-22T10:08:58Z edit .along/ISSUES/bug--otlp-endpoint-env-resolution.md
- 2026-12-22T10:09:17Z edit .along/ISSUES/bug--otlp-endpoint-env-resolution/plan.md
- 2026-12-22T10:09:43Z edit .along/ISSUES/bug--doctor-git-budget-test-timing.md (x2)
- 2026-12-22T10:09:45Z edit .along/ISSUES/bug--doctor-git-budget-test-timing/plan.md
