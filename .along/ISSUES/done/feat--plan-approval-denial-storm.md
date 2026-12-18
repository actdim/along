---
protocol: along
protocol_version: "4.9.1"
slug: plan-approval-denial-storm
type: feat
status: done
completed: 2026-12-18
priority: medium
created: 2026-12-16
updated: 2026-12-18
agent: claude-code
tags: [gates, ux, diagnostics]
blocked_by: [bug--gate-approval-baseline-false-positive, bug--stop-hook-denial-loop]
related: [bug--test-runs-pollute-global-diagnostics]
plan_status: approved
---

# Reduce repeated require_plan_approval denials and separate read-only checks from mutating calls

## Problem
`require_plan_approval` blocked 1637 times in the root repo, up to 452 times in one dialog. Read-only calls are denied the same way as mutating calls, and the hint does not change after repeated denials.

## Requirements
- REQ-1: After 3 or more identical denials in one session, the denial MUST name a concrete next step (e.g. `along plan draft`).
- REQ-2: Read-only tools (Read, Grep, read-only along commands) MUST NOT be denied by require_plan_approval.

## Observations & Open Questions (`2026-12-17`)
- `along gates stats` (`2026-12-17`): `require_plan_approval` shows `979` blocks alongside `cli_safety` (`33` blocks), `destructive_command` (`22` blocks, including PowerShell `$var` cleanup false alarms `d-4011b5`, `d-f3fb74` in clean temp dir removal), and `unresolved_gate_denial` wrap friction (`d-adb027`).
- **Open Questions**: Should this ticket stay strictly scoped to `require_plan_approval` (read-only separation + progressive next-step hints), or also evaluate cleaner handling when a plan revision intentionally supersedes earlier `- [ ]` checkboxes (`along plan supersede` / skipped markers) so `along wrap` does not require `--force-reason`?

## Acceptance Criteria
- [x] Test: read-only calls are allowed without an approved plan
- [x] Test: repeated denial carries the next-step hint
- [x] Automated tests passing
- [x] Automated tests passing
