---
protocol: along
protocol_version: "4.9.1"
slug: plan-approval-second-precision
type: bug
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [plan, session]
blocked_by: []
related: []
---

# Plan approval is refused when the reply falls in the same second as the plan edit

## Problem
`along plan approve` compares the plan's modification time, with fractions, with the time of the user's last message, stored in whole seconds (`_utc_now_iso` and `check_cli_approval`, `scripts/alongkit/session.py:171` and `:824`). A reply sent in the same second as the last plan edit counts as earlier, and approval is refused with `plan changed after the user's last message`. Waiting does not help until the user sends another message. Mostly scripted runs meet this.

## Requirements
- REQ-1: `record_user_prompt` MUST store the message time with sub-second precision.
- REQ-2: `check_cli_approval` MUST accept records with whole-second times written by earlier versions.

## Acceptance Criteria
- [ ] A plan written before a reply in the same second can be approved (test).
- [ ] A plan changed after the reply is still refused (test).
- [ ] Automated tests passing
