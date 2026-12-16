---
protocol: along
protocol_version: "4.9.1"
slug: plan-approval-denial-storm
type: feat
status: open
priority: medium
created: 2026-12-16
updated: 2026-12-16
agent: claude-code
tags: [gates, ux, diagnostics]
blocked_by: []
related: []
---

# Reduce repeated require_plan_approval denials and separate read-only checks from mutating calls

## Problem
`require_plan_approval` blocked 1637 times in the root repo, up to 452 times in one dialog. Read-only calls are denied the same way as mutating calls, and the hint does not change after repeated denials.

## Requirements
- REQ-1: After 3 or more identical denials in one session, the denial MUST name a concrete next step (e.g. `along plan draft`).
- REQ-2: Read-only tools (Read, Grep, read-only along commands) MUST NOT be denied by require_plan_approval.

## Acceptance Criteria
- [ ] Test: read-only calls are allowed without an approved plan
- [ ] Test: repeated denial carries the next-step hint
- [ ] Automated tests passing
- [ ] Automated tests passing
