---
protocol: along
protocol_version: "4.9.1"
slug: stop-hook-denial-loop
type: bug
status: open
priority: high
created: 2026-12-16
updated: 2026-12-16
agent: claude-code
tags: [hooks, gates, stop]
blocked_by: []
related: []
---

# Stop hook records its own denials as unresolved tool calls, causing recursive block and hook timeouts

## Problem
On Stop, test_before_stop and unresolved_gate_denial record their own denial IDs (e.g. d-b9ff5b, d-ebe043) as unresolved tool calls, so Stop is blocked again by its own denial and the agent loops. The opencode hook log also shows 10 s timeouts on Stop and PostToolUse.

## Requirements
- REQ-1: Denials raised on the Stop event MUST NOT be recorded as unresolved tool-call denials.
- REQ-2: A Stop caused by a previous Stop denial MUST NOT be blocked by that same denial.

## Acceptance Criteria
- [ ] Test: two consecutive Stop events with an unmet gate terminate
- [ ] Stop hook completes within the 10 s limit in the test fixture
- [ ] Automated tests passing
- [ ] Automated tests passing
