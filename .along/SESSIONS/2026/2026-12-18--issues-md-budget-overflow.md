---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-18
slug: issues-md-budget-overflow
agent: antigravity
branch: main
commit: 1fff0abd
summary: Record of debt--issues-md-budget-overflow
issues_advanced: []
issues_completed: [debt--issues-md-budget-overflow]
decisions: []
files: [.along/ISSUES/bug--codex-acp-headless-gaps.md, .along/ISSUES/bug--codex-acp-headless-gaps/plan.md, .along/ISSUES/bug--containment-grep-regex-as-path.md, .along/ISSUES/bug--containment-grep-regex-as-path/plan.md, .along/ISSUES/bug--doctor-hangs-on-submodules.md, .along/ISSUES/bug--doctor-hangs-on-submodules/plan.md, .along/ISSUES/bug--gate-approval-baseline-false-positive/plan.md, .along/ISSUES/bug--ledger-missing-events-dir/plan.md, .along/ISSUES/bug--linux-container-acp-hook-gaps.md, .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md, .along/ISSUES/bug--nested-subproject-test-run.md, .along/ISSUES/bug--nested-subproject-test-run/plan.md, .along/ISSUES/bug--projection-protection-false-positive-staged.md, .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md, .along/ISSUES/bug--stop-hook-denial-loop.md, .along/ISSUES/bug--stop-hook-denial-loop/plan.md, .along/ISSUES/bug--test-runs-pollute-global-diagnostics.md, .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md, .along/ISSUES/bug--worktree-lifecycle-context-gaps.md, .along/ISSUES/bug--worktree-lifecycle-context-gaps/plan.md, .along/ISSUES/debt--compose-style-env-references/plan.md, .along/ISSUES/debt--docker-config-and-env-file.md, .along/ISSUES/debt--docker-config-and-env-file/plan.md, .along/ISSUES/debt--external-runtime-inspection-gaps.md, .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md, .along/ISSUES/debt--issues-md-budget-overflow.md, .along/ISSUES/debt--issues-md-budget-overflow/plan.md, .along/ISSUES/debt--test-temp-dir-leak.md, .along/ISSUES/debt--test-temp-dir-leak/plan.md, .along/ISSUES/debt--unified-repo-config-yaml/plan.md, .along/ISSUES/feat--acp-runtime-bridge.md, .along/ISSUES/feat--acp-runtime-bridge/plan.md, .along/ISSUES/feat--along-command-permission-allowlist.md, .along/ISSUES/feat--along-command-permission-allowlist/plan.md, .along/ISSUES/feat--autonomous-multi-runtime-mvp.md, .along/ISSUES/feat--autonomous-multi-runtime-mvp/plan.md, .along/ISSUES/feat--harness-config-only-routing.md, .along/ISSUES/feat--harness-config-only-routing/plan.md, .along/ISSUES/feat--interactive-harness-inference-launch.md, .along/ISSUES/feat--interactive-harness-inference-launch/plan.md, .along/ISSUES/feat--multi-subproject-scope/plan.md, .along/ISSUES/feat--pi-custom-endpoint-support.md, .along/ISSUES/feat--pi-custom-endpoint-support/plan.md, .along/ISSUES/feat--plan-approval-denial-storm.md, .along/ISSUES/feat--plan-approval-denial-storm/plan.md, .along/ISSUES/feat--repo-test-along-home.md, .along/ISSUES/feat--repo-test-along-home/plan.md, .along/ISSUES/task--orchestration-runner-reliability-followup/plan.md, docs/topic--cli-reference.md, scripts/alongkit/budget.py, scripts/alongkit/commands/issue.py, scripts/alongkit/entities/__init__.py, scripts/alongkit/entities/projections.py, scripts/alongkit/entities/vocabulary.py, tests/test_context_budget.py]
---

# Session: Issues md budget overflow

## Summary
Record of debt--issues-md-budget-overflow

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

### Disclosed Gate Denials

- d-f08b49 [workspace_containment] D:\Src\my\actdim\public\along\docker (acknowledged): False positive of bug--containment-grep-regex-as-path: Grep regex starting with a backslash was read as a path; the search inside docker/ completed and nothing was skipped.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: issues-md-budget-overflow
- 2026-12-17T13:53:19Z edit .along/ISSUES/debt--issues-md-budget-overflow/plan.md
- 2026-12-17T20:45:58Z plan approved (along plan approve) approved_via: cli, plan_sha256: e8fe1f891299
- 2026-12-17T21:03:41Z edit .along/ISSUES/bug--ledger-missing-events-dir/plan.md
- 2026-12-17T21:05:20Z edit .along/ISSUES/bug--doctor-hangs-on-submodules/plan.md
- 2026-12-17T21:05:22Z edit .along/ISSUES/feat--repo-test-along-home/plan.md
- 2026-12-17T21:05:58Z edit .along/ISSUES/feat--repo-test-along-home.md (x2)
- 2026-12-17T21:06:03Z edit .along/ISSUES/task--orchestration-runner-reliability-followup/plan.md
- 2026-12-17T21:06:56Z edit .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md
- 2026-12-17T21:07:06Z edit .along/ISSUES/bug--gate-approval-baseline-false-positive/plan.md
- 2026-12-17T21:07:06Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-17T21:07:11Z edit .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md (x2)
- 2026-12-17T21:07:24Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-17T21:07:33Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps.md
- 2026-12-17T21:07:33Z edit .along/ISSUES/feat--acp-runtime-bridge.md
- 2026-12-17T21:07:37Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps.md
- 2026-12-17T21:07:43Z edit .along/ISSUES/bug--doctor-hangs-on-submodules.md
- 2026-12-17T21:07:47Z edit .along/ISSUES/debt--external-runtime-inspection-gaps.md
- 2026-12-17T21:07:47Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-17T21:08:00Z edit .along/ISSUES/bug--containment-grep-regex-as-path/plan.md
- 2026-12-17T21:08:40Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md
- 2026-12-17T21:08:48Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-17T21:08:55Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-17T21:08:59Z edit .along/ISSUES/bug--codex-acp-headless-gaps.md (x2)
- 2026-12-17T21:09:04Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-17T21:09:06Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md
- 2026-12-17T21:09:18Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md (x3)
- 2026-12-17T21:09:59Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-17T21:10:16Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-17T21:10:27Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md (x3)
- 2026-12-17T21:10:52Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md (x2)
- 2026-12-17T21:10:56Z edit .along/ISSUES/feat--harness-config-only-routing.md (x2)
- 2026-12-17T21:11:18Z edit .along/ISSUES/feat--plan-approval-denial-storm/plan.md
- 2026-12-17T21:11:19Z edit .along/ISSUES/bug--worktree-lifecycle-context-gaps/plan.md
- 2026-12-17T21:11:49Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics.md
- 2026-12-17T21:11:50Z edit .along/ISSUES/bug--containment-grep-regex-as-path.md
- 2026-12-17T21:11:53Z edit .along/ISSUES/debt--test-temp-dir-leak.md
- 2026-12-17T21:11:55Z edit .along/ISSUES/bug--projection-protection-false-positive-staged.md
- 2026-12-17T21:11:55Z edit .along/ISSUES/feat--pi-custom-endpoint-support/plan.md
- 2026-12-17T21:11:57Z edit .along/ISSUES/bug--nested-subproject-test-run.md
- 2026-12-17T21:11:59Z edit .along/ISSUES/bug--stop-hook-denial-loop.md
- 2026-12-17T21:12:02Z edit .along/ISSUES/bug--worktree-lifecycle-context-gaps.md
- 2026-12-17T21:12:03Z edit .along/ISSUES/feat--plan-approval-denial-storm.md
- 2026-12-17T21:12:23Z edit .along/ISSUES/feat--pi-custom-endpoint-support.md (x2)
- 2026-12-17T21:13:19Z edit .along/ISSUES/feat--interactive-harness-inference-launch/plan.md
- 2026-12-17T21:13:36Z edit .along/ISSUES/feat--interactive-harness-inference-launch.md (x2)
- 2026-12-17T21:14:31Z edit .along/ISSUES/feat--repo-test-along-home/plan.md (x5)
- 2026-12-17T21:14:33Z edit .along/ISSUES/feat--repo-test-along-home.md
- 2026-12-17T21:16:03Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-17T21:16:07Z edit .along/ISSUES/feat--repo-test-along-home/plan.md (x2)
- 2026-12-17T21:16:09Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-17T21:16:21Z edit .along/ISSUES/feat--repo-test-along-home.md
- 2026-12-17T21:16:28Z edit .along/ISSUES/bug--nested-subproject-test-run.md
- 2026-12-18T10:30:48Z denied [workspace_containment] grep_search: Workspace containment violation [gate: workspace-containment]: Read outside the allowed scope: 'd:\.env|env_file|secrets\.env|volume'. To allow it, declare i...
- 2026-12-18T10:31:13Z denied [unresolved_gate_denial] : Turn Completion Rejected [gate: unresolved-gate-denial]: 1 tool call(s) denied by a gate in this turn are unresolved: d-f08b49 [workspace_containment] D:\Src...
- 2026-12-18T10:31:25Z acknowledged denial d-f08b49 [workspace_containment]: False positive of bug--containment-grep-regex-as-path: Grep regex starting with a backslash was read as a path; the search inside docker/ completed and nothing was skipped.
- 2026-12-18T10:31:30Z denied [unresolved_gate_denial] : Turn Completion Rejected [gate: unresolved-gate-denial]: 1 tool call(s) denied by a gate in this turn are unresolved: d-6ac8e2 [unresolved_gate_denial] Stop....
- 2026-12-18T11:01:16Z edit .along/ISSUES/debt--docker-config-and-env-file.md
- 2026-12-18T11:02:28Z edit .along/ISSUES/debt--docker-config-and-env-file/plan.md (x2)
- 2026-12-18T11:02:30Z denied [workspace_containment] grep_search: Workspace containment violation [gate: workspace-containment]: Read outside the allowed scope: 'd:\.env'. To allow it, declare it in read_roots (alias allowe...
- 2026-12-18T11:03:35Z resolved denial d-575d15 [workspace_containment] by retry
- 2026-12-18T11:03:49Z edit .along/ISSUES/debt--unified-repo-config-yaml/plan.md (x7)
- 2026-12-18T11:03:55Z denied [workspace_containment] grep_search: Workspace containment violation [gate: workspace-containment]: Read outside the allowed scope: 'd:\'. To allow it, declare it in read_roots (alias allowed_ro...
- 2026-12-18T11:16:59Z resolved denial d-8e0073 [workspace_containment] by retry
- 2026-12-18T11:17:14Z edit .along/ISSUES/feat--repo-test-along-home/plan.md (x2)
- 2026-12-18T11:17:17Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-18T11:17:43Z edit .along/ISSUES/feat--acp-runtime-bridge.md (x2)
- 2026-12-18T11:17:45Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T11:17:47Z edit .along/ISSUES/feat--acp-runtime-bridge.md
- 2026-12-18T11:18:06Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T11:18:08Z edit .along/ISSUES/bug--doctor-hangs-on-submodules/plan.md
- 2026-12-18T11:18:10Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-18T11:18:18Z edit .along/ISSUES/bug--codex-acp-headless-gaps.md
- 2026-12-18T13:10:15Z stop: 6 path(s) recorded by other sessions this turn were not counted
- 2026-12-18T13:45:04Z edit .along/ISSUES/bug--projection-protection-false-positive-staged.md
- 2026-12-18T13:45:47Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md (x5)
- 2026-12-18T14:33:22Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics.md
- 2026-12-18T14:36:16Z edit .along/ISSUES/debt--issues-md-budget-overflow/plan.md (x2)
- 2026-12-18T14:36:31Z edit .along/ISSUES/bug--ledger-missing-events-dir/plan.md (x2)
- 2026-12-18T14:36:46Z edit .along/ISSUES/debt--issues-md-budget-overflow/plan.md
- 2026-12-18T14:37:33Z edit .along/ISSUES/feat--repo-test-along-home/plan.md (x3)
- 2026-12-18T14:38:06Z edit .along/ISSUES/bug--doctor-hangs-on-submodules/plan.md (x2)
- 2026-12-18T14:38:07Z edit .along/ISSUES/feat--repo-test-along-home/plan.md
- 2026-12-18T14:38:09Z edit .along/ISSUES/bug--gate-approval-baseline-false-positive/plan.md
- 2026-12-18T14:38:16Z edit .along/ISSUES/feat--repo-test-along-home/plan.md
- 2026-12-18T14:38:18Z edit .along/ISSUES/bug--gate-approval-baseline-false-positive/plan.md
- 2026-12-18T14:38:29Z edit .along/ISSUES/feat--repo-test-along-home/plan.md (x2)
- 2026-12-18T14:38:29Z edit .along/ISSUES/bug--gate-approval-baseline-false-positive/plan.md
- 2026-12-18T14:38:49Z edit .along/ISSUES/bug--doctor-hangs-on-submodules/plan.md (x2)
- 2026-12-18T14:38:51Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md
- 2026-12-18T14:38:57Z edit .along/ISSUES/debt--compose-style-env-references/plan.md
- 2026-12-18T14:39:00Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md
- 2026-12-18T14:39:00Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:39:00Z edit .along/ISSUES/bug--doctor-hangs-on-submodules/plan.md
- 2026-12-18T14:39:08Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:39:08Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md
- 2026-12-18T14:39:14Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-18T14:39:14Z edit .along/ISSUES/bug--doctor-hangs-on-submodules/plan.md
- 2026-12-18T14:39:26Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md (x2)
- 2026-12-18T14:39:31Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:39:31Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md
- 2026-12-18T14:39:38Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-18T14:39:38Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:39:38Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md
- 2026-12-18T14:39:41Z edit .along/ISSUES/feat--repo-test-along-home/plan.md
- 2026-12-18T14:40:02Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md (x2)
- 2026-12-18T14:40:22Z edit .along/ISSUES/debt--compose-style-env-references/plan.md (x2)
- 2026-12-18T14:40:35Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:40:35Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-18T14:40:46Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:40:51Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-18T14:40:51Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-18T14:40:53Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:40:59Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-18T14:40:59Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-18T14:41:01Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:41:06Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-18T14:41:08Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:41:14Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-18T14:41:15Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:41:19Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:41:19Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-18T14:41:22Z edit .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md
- 2026-12-18T14:41:22Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:41:34Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-18T14:41:35Z edit .along/ISSUES/debt--unified-repo-config-yaml/plan.md
- 2026-12-18T14:41:40Z edit .along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md
- 2026-12-18T14:41:40Z edit .along/ISSUES/bug--projection-protection-false-positive-staged/plan.md
- 2026-12-18T14:41:41Z edit .along/ISSUES/debt--unified-repo-config-yaml/plan.md
- 2026-12-18T14:41:45Z edit .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md
- 2026-12-18T14:41:45Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-18T14:41:51Z edit .along/ISSUES/bug--containment-grep-regex-as-path/plan.md
- 2026-12-18T14:41:54Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-18T14:41:54Z edit .along/ISSUES/debt--unified-repo-config-yaml/plan.md
- 2026-12-18T14:41:59Z edit .along/ISSUES/bug--containment-grep-regex-as-path/plan.md
- 2026-12-18T14:42:01Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-18T14:42:01Z edit .along/ISSUES/debt--unified-repo-config-yaml/plan.md
- 2026-12-18T14:42:04Z edit .along/ISSUES/bug--containment-grep-regex-as-path/plan.md
- 2026-12-18T14:42:08Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-18T14:42:08Z edit .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md
- 2026-12-18T14:42:11Z edit .along/ISSUES/bug--containment-grep-regex-as-path/plan.md
- 2026-12-18T14:42:16Z edit .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md
- 2026-12-18T14:42:28Z edit .along/ISSUES/bug--containment-grep-regex-as-path/plan.md
- 2026-12-18T14:42:29Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T14:42:32Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-18T14:42:36Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T14:42:44Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md (x2)
- 2026-12-18T14:42:51Z edit .along/ISSUES/debt--docker-config-and-env-file/plan.md
- 2026-12-18T14:42:51Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-18T14:42:59Z edit .along/ISSUES/debt--docker-config-and-env-file/plan.md
- 2026-12-18T14:42:59Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:42:59Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-18T14:43:08Z edit .along/ISSUES/debt--docker-config-and-env-file/plan.md
- 2026-12-18T14:43:10Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:43:10Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-18T14:43:12Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T14:43:16Z edit .along/ISSUES/feat--pi-custom-endpoint-support/plan.md
- 2026-12-18T14:43:17Z edit .along/ISSUES/debt--test-temp-dir-leak/plan.md
- 2026-12-18T14:43:20Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T14:43:30Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:43:31Z edit .along/ISSUES/task--orchestration-runner-reliability-followup/plan.md
- 2026-12-18T14:43:35Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-18T14:43:38Z edit .along/ISSUES/task--orchestration-runner-reliability-followup/plan.md
- 2026-12-18T14:43:42Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-18T14:43:42Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:43:42Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T14:43:49Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-18T14:43:51Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T14:43:51Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:43:57Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-18T14:44:02Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T14:44:07Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-18T14:44:34Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md (x3)
- 2026-12-18T14:44:39Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md
- 2026-12-18T14:44:42Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-18T14:44:43Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md
- 2026-12-18T14:44:45Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-18T14:44:47Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md
- 2026-12-18T14:45:03Z edit .along/ISSUES/feat--plan-approval-denial-storm/plan.md
- 2026-12-18T14:45:03Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md
- 2026-12-18T14:45:10Z edit .along/ISSUES/feat--interactive-harness-inference-launch/plan.md
- 2026-12-18T14:45:19Z edit .along/ISSUES/bug--nested-subproject-test-run/plan.md
- 2026-12-18T14:45:28Z edit .along/ISSUES/feat--plan-approval-denial-storm/plan.md
- 2026-12-18T14:45:30Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md
- 2026-12-18T14:45:38Z edit .along/ISSUES/feat--plan-approval-denial-storm/plan.md (x2)
- 2026-12-18T14:45:40Z edit .along/ISSUES/bug--worktree-lifecycle-context-gaps/plan.md
- 2026-12-18T14:45:54Z edit .along/ISSUES/feat--plan-approval-denial-storm/plan.md
- 2026-12-18T14:46:38Z edit .along/ISSUES/bug--worktree-lifecycle-context-gaps/plan.md (x4)
- 2026-12-18T14:47:39Z denied [workspace_containment] grep_search: Workspace containment violation [gate: workspace-containment]: Read outside the allowed scope: 'd:\.env:ro|:ro'. To allow it, declare it in read_roots (alias...
- 2026-12-18T14:48:20Z edit .along/ISSUES/bug--codex-acp-headless-gaps/plan.md (x2)
- 2026-12-18T14:48:24Z edit .along/ISSUES/feat--harness-config-only-routing/plan.md
- 2026-12-18T14:48:28Z resolved denial d-a2ddcd [workspace_containment] by retry
- 2026-12-18T14:48:32Z edit .along/ISSUES/feat--repo-test-along-home.md (x2)
- 2026-12-18T14:48:46Z edit .along/ISSUES/feat--along-command-permission-allowlist/plan.md
- 2026-12-18T14:49:11Z edit .along/ISSUES/feat--along-command-permission-allowlist.md
- 2026-12-18T14:50:53Z edit .along/ISSUES/feat--autonomous-multi-runtime-mvp/plan.md
- 2026-12-18T14:51:29Z edit .along/ISSUES/feat--autonomous-multi-runtime-mvp.md (x2)
- 2026-12-18T18:48:55Z plan approved (along plan approve) approved_via: cli, plan_sha256: 0ba05782b51b
- 2026-12-18T18:49:18Z stop: 2 path(s) recorded by other sessions this turn were not counted
- 2026-12-18T21:31:14Z archived by scratch purge

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record (2, 2026-12-18T21:39:12Z)

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: issues-md-budget-overflow
- 2026-12-18T21:32:45Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-18T21:33:16Z edit scripts/alongkit/entities/vocabulary.py
- 2026-12-18T21:33:17Z edit scripts/alongkit/entities/__init__.py
- 2026-12-18T21:33:18Z edit scripts/alongkit/entities/projections.py
- 2026-12-18T21:33:19Z edit scripts/alongkit/commands/issue.py
- 2026-12-18T21:33:20Z edit scripts/alongkit/budget.py
- 2026-12-18T21:33:21Z edit docs/topic--cli-reference.md
- 2026-12-18T21:33:31Z edit tests/test_context_budget.py
- 2026-12-18T21:35:52Z edit .along/ISSUES/debt--issues-md-budget-overflow.md
- 2026-12-18T21:35:53Z edit .along/ISSUES/debt--issues-md-budget-overflow/plan.md
- 2026-12-18T21:39:09Z test pass (Wrap Quality Gate)
