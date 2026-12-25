---
protocol: along
protocol_version: "4.9.1"
slug: shell-snapshot-steals-foreign-writes
type: bug
status: done
completed: 2026-12-25
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [gates, regression]
blocked_by: []
related: [bug--stop-gate-false-positives, bug--stop-gate-empty-writes-fallback, bug--stop-hook-uncommitted-false-positives]
milestone: v5.0.0-agent-run-protocol-and-observability
plan_status: approved
---

# Stop plan gate charges a session for another session's write made during its shell command

## Problem
Observed 2026-12-25 (denial `d-151ee7`, session `claude--e223b28e`). That session edited only `.along/ISSUES/task--release-v5-0-cut/plan.md` and ran read-only shell commands (`along doctor`, `along sanitize`, `along version-bump --help`). Meanwhile session `claude--0a0f303f` (bound to `bug--hook-otel-export-noop`, approved plan) rewrote `tests/test_hook_ledger_tool_events.py` (mtime 18:21:43Z). At Stop (18:21:57Z) `require-plan-approval` denied the first session: "this turn changed tests/test_hook_ledger_tool_events.py with no approved plan".

The reverse also happened: the trace of `claude--0a0f303f` lists `.along/ISSUES/task--release-v5-0-cut/plan.md` in its `turn_writes`, a file only the first session wrote.

## Root cause
Introduced by `b4982cc9` under `bug--stop-gate-false-positives` (REQ-4), in `scripts/alongkit/hooks/predicates.py`:
1. Shell attribution is a tree diff: PreToolUse of a shell command stores `shell_pending.snap`, PostToolUse adds every path in `turnstate.changed_since(snap)` to this session's `turn_writes`. Any write by any other process during the command window is recorded as this session's own write.
2. At Stop, a change is excused as foreign only if it is in another session's writes AND not in `mine_keys` (`_norm_k(p) not in mine_keys`). Own writes always win, so the stolen path cannot be excused, even though `_other_live_session_paths` (REQ-3 of `bug--stop-hook-uncommitted-false-positives`) does attribute it to the other live issue.

## Why tests miss it
`tests/test_gates_traceability.py` covers sequential writes only: explicit file-tool writes by session A and by session B (`test_change_recorded_by_another_session_is_excused`, `test_path_written_by_both_sessions_counts`). The own-shell test (around line 368) writes only its own file inside the shell window. No test has session B write a file while session A's shell command is pending; `test_path_written_by_both_sessions_counts` even asserts the "own wins" rule, which is the outcome a stolen path gets.

## Requirements
- REQ-1: The Stop branch of `require-plan-approval` MUST NOT count a path whose only claim to this session is shell tree-diff attribution when another session recorded that path with an explicit file-tool write, or `_other_live_session_paths` attributes it to another live issue.
- REQ-2: A path this session wrote with an explicit file tool MUST still count, as today (`test_path_written_by_both_sessions_counts` keeps passing).
- REQ-3: Shell tree-diff attribution MUST be stored apart from explicit writes (for example `turn_shell_writes`) so Stop can tell the two apart, and it MUST NOT feed another session's excuse set as if it were an explicit write.
- REQ-4: A regression test MUST reproduce the overlap: session A PreToolUse shell, session B explicit write of `src/x.py`, session A PostToolUse shell, session A Stop: no denial for `src/x.py`.

## Acceptance Criteria
- [x] REQ-4 test fails at HEAD and passes after the fix (4 of the 6 new tests failed at HEAD, including `test_other_sessions_shell_diff_does_not_excuse_untraced`, the symmetric bypass).
- [x] Existing `tests/test_gates_traceability.py` Stop tests still pass (22 passed).
- [x] A path changed only by an untraced writer during A's shell window still counts for A (no new bypass): `test_untraced_change_during_own_shell_still_counts`, `test_own_shell_write_still_counts`.
- [x] Automated tests passing: full suite 3108 passed, 24 skipped.
