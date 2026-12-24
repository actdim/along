---
protocol: along
protocol_version: "4.9.1"
slug: gate-denial-lifecycle
type: feat
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [gates, denials]
blocked_by: []
related: [bug--redactor-sk-pattern-mangles-slugs, bug--gates-ack-approve-confusion]
plan_status: approved
---

# Gate denials: owner session, auto-settle when the target is gone, surface at start

## Problem

A gate denial (ledger `deny` event, `feat--anti-silent-fallback-gate`) blocks closing its
issue until it is redone, approved or acknowledged. In practice:

1. **No lifetime.** The denial belongs to the issue, not to the session that hit it. A denial
   from a session that ended long ago, possibly another agent's, blocks `wrap` / `issue done`
   in every later session. Nothing settles it when its own session ends.
2. **No re-evaluation.** A tool denial settles only by a retry on the same target digest
   (`resolve` via `retry`), by `approve` for procedural gates, or for
   `projection_protection` by a canonical regeneration. When the target no longer exists
   (file renamed or deleted, plan moved), the denial stays open forever.
3. **Found too late.** `along start` and session binding say nothing about unsettled denials.
   The agent learns about them only at `wrap`, and has to stop and ask the user about an event
   neither of them remembers.

Seen also from the Stop hook: it attributes other sessions' uncommitted edits to the current
session and asks it to `ack` a denial for work it did not do.

## Code today

- `scripts/alongkit/session.py` `denial_status` / `denial_blockers`: every `deny` event of
  the issue, any session, no age or existence check.
- `scripts/alongkit/hooks/predicates.py` `_resolve_retried_denials`: digest-match retry only;
  `record_tool_activity` on Stop settles only Stop denials (`stop-passed`).
- `scripts/alongkit/commands/lifecycle.py` `handle_start_command`: no denial output.

## Requirements
- REQ-1: A file-tool denial whose target path existed when denied and no longer exists in the workspace MUST be settled automatically (`resolve` via `target-gone`, with a note) the next time denials of the issue are evaluated. A denied create of a path that never existed MUST stay open.
- REQ-2: A denial recorded by a session that has ended (wrapped, or its binding released / replaced) MUST keep blocking closeout (decided by the user, 2026-12-23: no lifetime, no exemption); it MUST be marked inherited, with its session and age, wherever denials are listed.
- REQ-3: `along start <slug>` (and binding a session to an issue) MUST print the issue's unsettled denials (id, gate, target, session, age, inherited or not) and the commands to settle them, so the agent asks the user at the start of work, not at wrap.
- REQ-4: `along gates denials` MUST show for each denial the recording session and whether that session is still active.
- REQ-5: The Stop check of [gate: require-plan-approval] MUST NOT attribute to the current session a change another session wrote during the current turn, also when that session has started a new turn since (today its `turn_writes` is reset on each of its prompts, `hooks/predicates.py` around lines 827 and 2110-2150). Observed 2026-12-23: a session reading code was told it changed `scripts/along_kb_sync.py` and `scripts/alongkit/provenance.py`, which another session edited and committed (`4ecb82f0`) during that turn.

## Acceptance Criteria
- [x] Test: denial on a file that is then deleted -> settled as `target-gone`, wrap passes
- [x] Test: denied create of a new file, never created -> stays open
- [x] Test: denial from an ended session -> listed as inherited, still blocks wrap
- [x] Test: `along start` on an issue with an open denial prints it
- [x] Test: two sessions; B writes a file, starts a new turn; A's Stop does not hold A for it
- [x] `docs/` topic on gates / denials updated
- [x] Automated tests passing
