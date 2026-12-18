---
protocol: along
protocol_version: "4.9.1"
slug: stop-hook-denial-loop
type: bug
status: done
completed: 2026-12-18
priority: high
created: 2026-12-16
updated: 2026-12-18
agent: claude-code
tags: [hooks, gates, stop]
blocked_by: [bug--gate-approval-baseline-false-positive]
related: [feat--plan-approval-denial-storm, bug--codex-acp-headless-gaps]
plan_status: approved
---

# Stop hook records its own denials as unresolved tool calls, causing recursive block and hook timeouts

## Problem
On Stop, test_before_stop and unresolved_gate_denial record their own denial IDs (e.g. d-b9ff5b, d-ebe043) as unresolved tool calls, so Stop is blocked again by its own denial and the agent loops. The opencode hook log also shows 10 s timeouts on Stop and PostToolUse.

## Requirements
- REQ-1: Denials raised on the Stop event MUST NOT be recorded as unresolved tool-call denials.
- REQ-2: A Stop caused by a previous Stop denial MUST NOT be blocked by that same denial.

## Observations & Open Questions (`2026-12-17`)
- During `spike--acp-runtime-hook-parity`, Codex ACP (`d-b85ca0` -> `d-38ad21`) and Claude ACP hit repeated Stop `unresolved_gate_denial` blocks before `stop_hook_active` allowed ending, while OpenCode returned JSON-RPC `-32603` on Stop gate rejection.
- **Open Question**: Should `Stop` gate rejections be excluded from `unresolved_gate_denial` tracking globally across all runtimes, and what bounded retry count (`stop_hook_active` on turn 2) should apply?

## Acceptance Criteria
- [x] Test: two consecutive Stop events with an unmet gate terminate
- [x] Stop hook completes within the 10 s limit in the test fixture
- [x] Automated tests passing
- [x] Automated tests passing
