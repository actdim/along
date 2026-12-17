---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-17
slug: acp-runtime-hook-parity
agent: antigravity
branch: main
commit: b5c4833d
summary: Probe codex-local, pi ACP check, Linux containers, and write bridge verdict
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [spike--acp-runtime-hook-parity]
decisions: []
files: [.along/ISSUES/bug--codex-acp-headless-gaps.md, .along/ISSUES/bug--codex-hooks-not-enforced.md, .along/ISSUES/bug--gate-issue-prefix-missing-spike.md, .along/ISSUES/bug--gate-issue-prefix-missing-spike/plan.md, .along/ISSUES/bug--init-relative-hook-command.md, .along/ISSUES/bug--linux-container-acp-hook-gaps.md, .along/ISSUES/debt--compose-style-env-references.md, .along/ISSUES/debt--external-runtime-inspection-gaps.md, .along/ISSUES/debt--issues-md-budget-overflow.md, .along/ISSUES/debt--test-runner-affected-mode.md, .along/ISSUES/debt--test-temp-dir-leak.md, .along/ISSUES/debt--unified-host-config-yaml.md, .along/ISSUES/debt--unified-host-config-yaml/plan.md, .along/ISSUES/debt--unified-repo-config-yaml.md, .along/ISSUES/feat--acp-runtime-bridge.md, .along/ISSUES/feat--acp-runtime-bridge/plan.md, .along/ISSUES/feat--host-local-inference-endpoint.md, .along/ISSUES/feat--host-local-inference-endpoint/plan.md, .along/ISSUES/feat--repo-test-along-home.md, .along/ISSUES/spike--acp-runtime-hook-parity.md, tests/conformance/README.md, tests/conformance/acp_probe.py, tests/test_acp_probe_logger.py]
---

# Session: Acp runtime hook parity

## Summary
Probe codex-local, pi ACP check, Linux containers, and write bridge verdict

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Archived without completing: Wrapped with open plan checklist items: Revision 4 Steps 5-7 acceptance items were superseded by Revision 5 and moved to feat--harness-config-only-routing; d-adb027 disclosed and confirmed by user

### Disclosed Gate Denials

- d-adb027 [workspace_containment] D:\Tools\pnpm\bin\opencode.ps1 (acknowledged): Read-only check of Windows opencode.ps1 shim outside workspace flagged by workspace_containment; told user and did not repeat.

Plan: kept with the issue (`plan/plan.md`, 4 revision(s)).

### Execution Trace

#### Execution Trace: acp-runtime-hook-parity
- 2026-12-11T22:56:02Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-11T23:10:54Z edit .along/ISSUES/debt--test-temp-dir-leak.md
- 2026-12-11T23:45:53Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'rm -rf "C:/Users/Borodaev/AppData/Local/npm-cache/_npx/a7b6ec21b7c57c69"': 'C:/Users/Borodaev/AppData/Local/npm-cac...
- 2026-12-11T23:46:15Z resolved denial d-1f935a [destructive_command] by retry
- 2026-12-11T23:50:54Z denied [require_active_issue] write_to_file: Mandatory Issue Anchoring Violation [gate: require-active-issue]: Active session 'acp-runtime-hook-parity' is not bound to an in-progress issue in .along/ISS...
- 2026-12-11T23:51:26Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-11T23:52:50Z denied [require_active_issue] write_to_file: Mandatory Issue Anchoring Violation [gate: require-active-issue]: Active session 'acp-runtime-hook-parity' is not bound to an in-progress issue in .along/ISS...
- 2026-12-11T23:54:08Z edit .along/ISSUES/bug--gate-issue-prefix-missing-spike.md
- 2026-12-11T23:54:31Z edit .along/ISSUES/bug--gate-issue-prefix-missing-spike/plan.md
- 2026-12-11T23:55:10Z denied [unresolved_gate_denial] : Turn Completion Rejected [gate: unresolved-gate-denial]: 1 tool call(s) denied by a gate in this turn are unresolved: d-27c7a8 [require_active_issue] D:\Src\...
- 2026-12-11T23:55:15Z acknowledged denial d-27c7a8 [require_active_issue]: Not written: require-active-issue misses spike-- prefix; filed bug--gate-issue-prefix-missing-spike, plan awaits user approval; user told.
- 2026-12-11T23:55:22Z denied [unresolved_gate_denial] : Turn Completion Rejected [gate: unresolved-gate-denial]: 1 tool call(s) denied by a gate in this turn are unresolved: d-efa274 [unresolved_gate_denial] Stop....
- 2026-12-12T00:08:55Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-12T00:10:07Z edit tests/conformance/acp_probe.py
- 2026-12-12T00:10:41Z edit tests/test_acp_probe_logger.py (x2)
- 2026-12-12T00:10:58Z edit tests/conformance/README.md
- 2026-12-12T00:11:29Z edit tests/conformance/acp_probe.py
- 2026-12-12T00:13:39Z edit .along/ISSUES/bug--init-relative-hook-command.md
- 2026-12-12T00:14:33Z edit tests/conformance/acp_probe.py (x5)
- 2026-12-12T00:14:45Z edit tests/test_acp_probe_logger.py
- 2026-12-12T00:15:02Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'rm -rf tests/fixtures/acp/claude/create-allow.*': 'tests/fixtures/acp/claude/create-allow.*' holds uncommitted work...
- 2026-12-12T01:30:25Z resolved denial d-0bf7f1 [destructive_command] by retry
- 2026-12-12T01:30:31Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'rm -rf /c/Users/Borodaev/AppData/Local/Temp/along-acp-probe-l3l32f70 /c/Users/Borodaev/AppData/Local/Temp/along-acp...
- 2026-12-12T01:30:42Z resolved denial d-f72693 [destructive_command] by retry
- 2026-12-12T01:36:47Z edit tests/conformance/acp_probe.py (x2)
- 2026-12-12T01:38:49Z denied [test_before_stop] : Turn Completion Rejected [gate: test-before-stop]: Source files were modified in this session (tests/conformance/README.md, tests/conformance/acp_probe.py, t...
- 2026-12-12T01:41:34Z plan approved (along plan approve) approved_via: cli, plan_sha256: 7005365efd3d
- 2026-12-12T01:48:28Z test FAIL (along test [affected])
- 2026-12-12T02:03:04Z edit tests/conformance/acp_probe.py (x3)
- 2026-12-12T02:03:13Z edit tests/test_acp_probe_logger.py
- 2026-12-12T02:03:40Z edit tests/conformance/acp_probe.py
- 2026-12-12T02:04:54Z edit .along/ISSUES/bug--codex-hooks-not-enforced.md
- 2026-12-12T02:05:16Z edit .along/ISSUES/spike--acp-runtime-hook-parity.md
- 2026-12-12T02:05:37Z edit .along/ISSUES/debt--test-runner-affected-mode.md
- 2026-12-12T02:08:31Z test pass (Pre-Commit Quality Gate)
- 2026-12-12T20:28:18Z edit tests/conformance/acp_probe.py
- 2026-12-12T20:28:22Z edit tests/test_acp_probe_logger.py
- 2026-12-12T20:31:51Z test pass (Pre-Commit Quality Gate)
- 2026-12-12T22:43:00Z edit tests/conformance/acp_probe.py
- 2026-12-12T22:43:03Z edit tests/test_acp_probe_logger.py
- 2026-12-12T22:59:50Z edit tests/conformance/acp_probe.py
- 2026-12-12T22:59:53Z edit tests/test_acp_probe_logger.py
- 2026-12-12T23:03:32Z test pass (Pre-Commit Quality Gate)
- 2026-12-14T12:14:30Z edit .along/ISSUES/feat--host-local-inference-endpoint.md
- 2026-12-14T12:39:34Z edit .along/ISSUES/debt--unified-host-config-yaml.md
- 2026-12-14T18:08:36Z edit .along/ISSUES/debt--unified-host-config-yaml/plan.md (x2)
- 2026-12-14T18:08:40Z edit .along/ISSUES/feat--host-local-inference-endpoint/plan.md
- 2026-12-14T18:12:55Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-14T19:52:42Z stop: 53 path(s) recorded by other sessions this turn were not counted
- 2026-12-14T21:27:55Z edit .along/ISSUES/debt--unified-host-config-yaml/plan.md (x3)
- 2026-12-14T21:28:01Z edit .along/ISSUES/debt--unified-host-config-yaml.md
- 2026-12-14T23:23:58Z edit .along/ISSUES/feat--host-local-inference-endpoint/plan.md
- 2026-12-14T23:24:03Z edit .along/ISSUES/feat--host-local-inference-endpoint.md
- 2026-12-15T17:18:34Z edit .along/ISSUES/debt--compose-style-env-references.md
- 2026-12-15T17:18:41Z edit .along/ISSUES/debt--unified-repo-config-yaml.md (x2)
- 2026-12-16T12:23:53Z plan recorded: revision 2 (along plan revise): Order after bug--init-relative-hook-command and bug--codex-hooks-not-enforced, re-probe Codex on Windows, run Linux container scenarios, write verdict into feat--acp-runtime-bridge, and close spike
- 2026-12-16T14:11:07Z plan approved (along plan approve) approved_via: cli-unverified, plan_sha256: 2be6088f6bee
- 2026-12-16T21:28:18Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-16T21:29:23Z edit tests/conformance/acp_probe.py
- 2026-12-16T21:32:40Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'Remove-Item -Recurse -Force $cprobe -ErrorAction SilentlyContinue': '$cprobe' holds a variable that cannot be expan...
- 2026-12-16T21:34:37Z resolved denial d-4011b5 [destructive_command] by retry
- 2026-12-16T21:37:26Z edit .along/ISSUES/spike--acp-runtime-hook-parity.md
- 2026-12-16T21:47:09Z denied [workspace_containment] read_file: Workspace containment violation [gate: workspace-containment]: Read outside the allowed scope: 'd:\tools\pnpm\bin\opencode.ps1'. To allow it, declare it in r...
- 2026-12-16T23:19:22Z plan approved (along plan approve) approved_via: cli-unverified, plan_sha256: 3f238a790523
- 2026-12-17T11:36:15Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'Remove-Item -Recurse -Force "C:\Users\Borodaev\.gemini\antigravity\brain\ec2e2eb3-50d0-4aa1-bd0d-a8b4d75dc5be\scrat...
- 2026-12-17T11:36:17Z resolved denial d-f3fb74 [destructive_command] by retry
- 2026-12-17T11:37:50Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps.md
- 2026-12-17T11:37:51Z edit .along/ISSUES/bug--codex-acp-headless-gaps.md
- 2026-12-17T11:37:53Z edit .along/ISSUES/spike--acp-runtime-hook-parity.md
- 2026-12-17T11:37:54Z edit .along/ISSUES/feat--acp-runtime-bridge.md
- 2026-12-17T11:37:55Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-17T11:44:56Z test FAIL (along test [affected])
- 2026-12-17T11:46:04Z acknowledged denial d-adb027 [workspace_containment]: Read-only check of Windows opencode.ps1 shim outside workspace flagged by workspace_containment; told user and did not repeat.
- 2026-12-17T11:46:52Z test FAIL (along test [affected])
- 2026-12-17T11:47:16Z test pass (along test [affected])
- 2026-12-17T13:38:10Z edit .along/ISSUES/debt--issues-md-budget-overflow.md
- 2026-12-17T13:38:11Z edit .along/ISSUES/feat--repo-test-along-home.md
- 2026-12-17T13:46:19Z edit .along/ISSUES/debt--external-runtime-inspection-gaps.md
- 2026-12-17T13:46:33Z test pass (along test [affected])
- 2026-12-17T13:46:48Z bypass [tests] (unverified): Only failure in full fallback run is issues_md_bytes 8192 B limit exceeded by open backlog (tracked in debt--issues-md-budget-overflow); spike probe test tests/test_acp_probe_logger.py passed 8/8
- 2026-12-17T13:46:48Z bypass [wrap-checks] (unverified): Revision 4 Steps 5-7 acceptance items were superseded by Revision 5 and moved to feat--harness-config-only-routing; d-adb027 disclosed and confirmed by user
- 2026-12-17T13:46:51Z Wrapped with open plan checklist items: Revision 4 Steps 5-7 acceptance items were superseded by Revision 5 and moved to feat--harness-config-only-routing; d-adb027 disclosed and confirmed by user
