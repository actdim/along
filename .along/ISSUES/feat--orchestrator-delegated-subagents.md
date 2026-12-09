---
protocol: along
protocol_version: "4.9.1"
slug: orchestrator-delegated-subagents
type: feat
status: open
priority: medium
created: 2026-12-09
updated: 2026-12-09
agent: claude-code
tags: [orchestrator, subagent, delegation, hooks]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [feat--acp-runtime-bridge, feat--subagent-queue-and-session-binding]
related: [feat--team-typed-handoff-mailbox, feat--team-worktree-lifecycle, feat--clean-turn-context-isolation-in-along-team]
---

# Orchestrator-owned delegation: along run spawn/wait/output and write-subagent deny hook

## Problem

Native subagents (Claude Code Task/Agent, Antigravity `invoke_subagent`) run under their own conversation or
session id, unbound to the issue, so their edits are unattributed and gates misjudge them.
`feat--subagent-queue-and-session-binding` makes the child bind itself by prose contract.
`ADR-2026-12-09--orchestrator-owned-write-delegation` decides that in orchestrated and autonomous runs
write-capable delegation goes through the orchestrator, with native subagents kept for read-only work.
Reference: bb manager threads (`bb thread spawn --parent-thread`, `wait`, `output`, exposed to agents by a
built-in skill) and its PreToolUse deny of native subagent tools.

## Requirements
- REQ-1: The CLI MUST provide `along run spawn --parent <run_id> --issue <slug> [--role R] [--runtime X]
  --prompt <text|@file>`, `along run wait <run_id> [--timeout]` and `along run output <run_id> [--json]`;
  a spawned child run MUST be bound to the issue before launch and record its parent run id.
- REQ-2: Child results MUST be returned as a structured receipt (status, issue, commit, attributed files,
  tests run, open external steps), the same shape as the queue contract of
  `feat--subagent-queue-and-session-binding`.
- REQ-3: In orchestrated and autonomous runs, a PreToolUse gate MUST deny write-capable native subagent
  tools on runtimes whose hooks can deny, with a message naming `along run spawn`; read-only subagent types
  MUST stay allowed; interactive sessions MUST be unaffected unless opted in.
- REQ-4: A skill (or `along-team` section) MUST teach agents the spawn / wait / output loop, including a
  clean-context reviewer step.
- REQ-5: Dashboard and Telegram card MUST show parent and child runs as a tree.

## Acceptance Criteria
- [ ] An orchestrated run spawns two child runs, waits, and collects receipts; children appear under the parent in the dashboard.
- [ ] A native write-capable subagent call in an orchestrated Claude Code run is denied with the spawn hint; a read-only one passes.
- [ ] Interactive sessions keep native subagents.
- [ ] Automated tests passing (`python .along/scripts/test.py -q`).
