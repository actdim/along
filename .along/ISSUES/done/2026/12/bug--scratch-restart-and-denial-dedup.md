---
protocol: along
protocol_version: "4.9.1"
slug: scratch-restart-and-denial-dedup
type: bug
status: done
completed: 2026-12-14
priority: medium
created: 2026-12-14
updated: 2026-12-14
agent: antigravity
tags: [hooks, gates, session]
blocked_by: []
related: []
plan_status: approved
---

# Preserve plan approval on scratch restart and deduplicate procedural gate denials

During execution of `feat--explicit-runtime-config-and-cli`, three interacting bugs in session state and hook denial logging caused 95 spurious `require_plan_approval` `deny` ledger events even though the issue plan was already approved:

1. `session._init_session_unlocked(..., force_restart=True)` (`scripts/alongkit/session.py:2085-2102`, invoked by `along scratch init --restart`) unconditionally resets `state.json` to `phase: "inquiry"` and `plan_approved: false`, ignoring an already-approved issue plan (`plan_status: approved`) and an approved session binding.
2. `predicates.check_mutation_authorization` (`scripts/alongkit/hooks/predicates.py:1804-1807`) treats `is_plan_approved(...) == True` as insufficient when `state.json` `phase` is `"inquiry"` (`not in EDIT_PHASES`). Under `AntigravityAdapter` (`ask_capable = True`), this returns `GateDecision.ASK` while `engine.py:95` records a `deny` event in `events.jsonl` on every file edit.
3. `predicates._record_denial_event` (`scripts/alongkit/hooks/predicates.py:440-441`) returns early when `procedural=True` before adding the entry to `trace["open_denials"]`, disabling `(gate, digest)` deduplication and causing duplicate `deny` events per tool call on the same file. Additionally, `along scratch phase <slug> execution --approve` (`scripts/alongkit/commands/scratch.py:222-229`) updates `state.json` without emitting a ledger `approve` event when appropriate.

## Requirements
- REQ-1: `session._init_session_unlocked` MUST preserve `phase: "execution"` and `plan_approved: true` on `force_restart=True` when the bound session or `issue_plan_state` already holds a valid plan approval on this machine.
- REQ-2: `predicates._record_denial_event` MUST deduplicate repeated `deny` events per `(gate, digest)` even when `procedural=True`.
- REQ-3: `hooks/engine.py` and `predicates.check_mutation_authorization` MUST NOT record duplicate or unblocked `ASK` denials when an already-approved issue plan is active, and `along scratch phase --approve` / `scratch init` reconciliation MUST keep the event ledger consistent when restoring an approved session.

## Acceptance Criteria
- [x] `along scratch init <slug> --steps N --restart` after `along start <slug>` on an approved issue plan preserves `phase: execution` and `plan_approved: true`.
- [x] `procedural=True` gate denials deduplicate by `(gate, digest)` in `events.jsonl` instead of appending a new `deny` on every edit to the same target.
- [x] Automated tests in `python .along/scripts/test.py` cover both `scratch init --restart` with an approved plan and procedural denial deduplication.
