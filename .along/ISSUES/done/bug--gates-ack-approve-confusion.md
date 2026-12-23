---
protocol: along
protocol_version: "4.9.1"
slug: gates-ack-approve-confusion
type: bug
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [gates, denials, docs]
blocked_by: []
related: [feat--gate-denial-lifecycle]
plan_status: approved
---

# along gates ack ignores a reply the user already gave; ack vs approve is undocumented

## Problem

Observed in a user session: the user had already chosen "acknowledge and close". The agent ran
`along gates ack ...`; `along wrap` still refused with "acknowledged gate denial(s) awaiting
the user's reply". Only `along gates approve --issue ... --all` let it through. From the gate
messages the agent could not tell what `ack` and `approve` each mean or which one fits.

## Cause

- `scripts/alongkit/session.py` `denial_status`: an `ack` counts only when the user's last
  prompt is later than the ack (`verified = prompt_at > ack_at`). A decision the user gave
  before the agent ran `ack` never counts, so the agent must ask a second time.
- `scripts/alongkit/commands/gates.py` `handle_gates_command` help lists `check`, `stats`,
  `denials`, `ack`; `approve` is missing.
- `session.denial_blockers` tells the agent only to "retry ... or tell the user and run
  'along gates ack'"; `approve` is mentioned only in the wrap error (`lifecycle.py`).
- The ALONG-PROTOCOL gate line `[gate: unresolved_gate_denial]` mentions only `along gates ack`.

## Requirements
- REQ-1: `along gates --help` MUST list `approve` and state in one line each when to use `ack` (user told what was left undone; closes after their next reply) and `approve` (user already decided to accept the denial; closes now).
- REQ-2: The closeout and `wrap` denial messages MUST name both commands with the same one-line distinction.
- REQ-3: When the user's last message is newer than the denial and the agent runs `ack`, the ack MUST be accepted as verified (the reply already happened), or the command MUST say that `approve` is the right command here.
- REQ-4: The `.along/PROTOCOL.md` procedure for denials MUST describe `ack` vs `approve`.

## Acceptance Criteria
- [x] Test: help output contains `approve`
- [x] Test: user reply after denial, then `ack` -> wrap not blocked (or `ack` points to `approve`)
- [x] Gate messages name both commands
- [x] Automated tests passing
