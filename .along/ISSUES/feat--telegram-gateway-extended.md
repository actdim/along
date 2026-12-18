---
protocol: along
protocol_version: "4.9.1"
slug: telegram-gateway-extended
type: feat
status: open
priority: low
created: 2026-12-18
updated: 2026-12-18
agent: claude-code
tags: [telegram, gateway, operator-ux, follow-up]
blocked_by: [feat--agent-execution-gate-telegram]
related: [feat--agent-execution-gate-telegram, feat--autonomous-multi-runtime-mvp, feat--agent-chat-adapters-discord-slack-mattermost-matrix]
---

# Telegram gateway beyond the MVP

## Problem
feat--agent-execution-gate-telegram was cut to an MVP on 2026-12-18: callback buttons, Approve / Reject on tool
escalations, answering agent questions, and `/task "<title>"`. The parts below were moved out of it so the autonomous
epic can close. They make remote operation more comfortable but nothing in the MVP flow depends on them.

## Requirements
- REQ-1: Issue browsing from the chat: `/issues` (open issues with status and plan status, paged) and inline search
  by slug or title, with a button to start a run on the selected issue.
- REQ-2: Plan approval from Telegram: show a plan summary with a link to the full text and Approve / Reject buttons
  that run the same approval path as `along plan approve` (recorded as approved via telegram, operator id in the record).
- REQ-3: Rooms: route each repository or environment to its own chat or forum topic, configured in the host
  `config.yaml` (`feedback.transports.telegram`), instead of one chat for everything.
- REQ-4: Several operators: an operator list with roles (observer, approver), and a defined result when two operators
  press conflicting buttons (first decision wins, the second gets a clear notice).
- REQ-5: Telegram Mini App with a run dashboard (active runs, run card history, open questions and escalations).
- REQ-6: Extra dispatch flags on `/run` and `/task` (runtime, model, effort, inference endpoint) validated against the
  same rules as the CLI.

## Acceptance Criteria
- [ ] `/issues` lists open issues and a run can be started from the list.
- [ ] A plan is approved from Telegram and the approval is recorded with the operator id.
- [ ] Two repositories post to two different chats or topics from config only.
- [ ] Conflicting decisions from two operators resolve to the first one, and the second operator is told so.
- [ ] The Mini App shows active runs and pending questions.
- [ ] Dispatch flags given in Telegram are checked like CLI flags; an invalid value is rejected with the CLI's message.
- [ ] Automated tests passing.

## Notes
- Start only after the MVP (feat--agent-execution-gate-telegram) is done and has been used on a real VPS; usage will
  show which of REQ-1..6 matter first.
- Not part of feat--autonomous-multi-runtime-mvp.
