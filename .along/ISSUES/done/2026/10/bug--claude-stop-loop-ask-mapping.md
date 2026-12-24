---
protocol: along
protocol_version: "4.4.2"
slug: claude-stop-loop-ask-mapping
type: bug
status: done
completed: 2026-10-01
priority: high
created: 2026-10-01
updated: 2026-10-01
agent: claude-code
tags: [hooks, claude, stop]
milestone: v4.5.0-multi-user-merge-automation
blocked_by: []
related: [bug--claude-hook-manifest-flat-schema]
---

# Claude Stop gates can loop and ASK decisions are downgraded to DENY

## Problem
- Stop gates answer with exit 2, which makes Claude Code continue the turn. The adapter ignores
  the payload's `stop_hook_active` flag, so an unsatisfiable Stop gate re-blocks forever.
- `HookEngine.evaluate()` converts `ASK` into `DENY` for every runtime except antigravity, and
  `ClaudeCodeAdapter.format_response()` only knows exit codes. Claude Code supports a native ask
  through the PreToolUse JSON output (`hookSpecificOutput.permissionDecision: "ask"`).

## Requirements
- REQ-1: On Stop with `stop_hook_active: true` the gate result is reported once more as a
  warning, not a block (no second forced continuation).
- REQ-2: Claude adapter emits JSON decisions for PreToolUse (`deny` with reason, `ask` with
  reason) and keeps exit 2 as fallback; ASK reaches Claude as ask.

## Acceptance Criteria
- [x] Stop with `stop_hook_active` does not block (evidence: tests/test_hooks_claude.py::TestClaudeDecisionOutput::test_stop_blocks_once_then_reports)
- [x] Workspace-containment read outside scope asks in Claude instead of denying (evidence: tests/test_workspace_containment.py::TestReadWriteAsymmetry::test_sibling_read_asks_interactively; engine keeps ASK via scripts/alongkit/hooks/adapters/__init__.py::can_ask with ClaudeCodeAdapter.ask_capable = True; tests/test_hooks_claude.py::TestClaudeDecisionOutput::test_ask_uses_native_permission_decision)
- [x] Automated tests passing (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed)
