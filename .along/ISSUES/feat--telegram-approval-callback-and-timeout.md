---
protocol: along
protocol_version: "4.9.1"
slug: telegram-approval-callback-and-timeout
type: feat
status: open
priority: high
created: 2026-12-19
updated: 2026-12-19
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# Telegram live card: inline approval callback and timeout fail-safe

## Problem
The v5.0.0 Definition of Done requires a Telegram Bot live status card with in-place updates, an inline approval callback, and a timeout fail-safe. `scripts/alongkit/telegram.py` edits the card in place (`editMessageText`), but contains no `inline_keyboard` or `callback_query` handling. Approval buttons cannot be sent or received, and the timeout behaviour is not covered by tests.

## Requirements
- REQ-1: The live card MUST render inline Approve and Deny buttons bound to one pending gate decision id.
- REQ-2: Button presses MUST be consumed as `callback_query` updates, MUST be accepted only when the decision id matches the pending gate, MUST be answered with `answerCallbackQuery`, and stale presses MUST be ignored.
- REQ-3: If no decision arrives within the configured timeout, the gate MUST fail closed (deny) and the card MUST be edited to show the timeout.

## Acceptance Criteria
- [ ] Tests cover Approve, Deny, stale callback ignored, and duplicate press.
- [ ] Tests cover timeout: gate denies and the card is edited to the timeout state.
- [ ] `docs/topic--agent-run-protocol.md` and `docs/topic--runtime-hooks-and-gates.md` describe the approval flow.
- [ ] Automated tests passing.
