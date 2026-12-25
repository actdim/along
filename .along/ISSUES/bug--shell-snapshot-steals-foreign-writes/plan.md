# Plan: Stop plan gate must not charge a session for another session's write

Issue: `bug--shell-snapshot-steals-foreign-writes` (milestone v5.0.0, priority high).
Execution Mode: Direct (2 files: `scripts/alongkit/hooks/predicates.py`, `tests/test_gates_traceability.py`; one subsystem).
Verify: `tests/test_gates_traceability.py` and the hook test files, then the full suite `python .along/scripts/test.py`.

## 1. Root cause (from the issue)
- PostToolUse of a shell command adds every path in `turnstate.changed_since(shell_pending.snap)` to `turn_writes`, the same list that holds explicit file-tool writes (`predicates.py` around line 765-776). A write by another session during the command window becomes this session's "own" write.
- At Stop (`predicates.py` around line 1480-1531) a change is foreign only if another session claims it AND it is not in `mine_keys`. Own writes always win, so the stolen path is counted even though `_other_live_session_paths` attributes it to another live issue.
- Other sessions' `turn_writes` (including their own shell diffs) feed the excuse set, so the defect is symmetric.

## 2. Change
1. Recording (`record_tool_activity`, shell branch, PostToolUse): put the tree-diff paths in a new list `turn_shell_writes` (normalized, capped at 500 like `turn_writes`). Paths parsed from the command line by `_extract_target_files` stay explicit (`_record_write_targets` -> `turn_writes`), as today.
2. Prompt rotation (UserPromptSubmit): reset `turn_shell_writes` to `[]` together with `turn_writes`. No `prev_turn_shell_writes`: the previous-turn excuse only reads explicit writes.
3. Stop (`check_mutation_authorization`, STOP branch):
   - `mine_explicit` = `turn_writes`; `mine_shell` = `turn_shell_writes` plus the diff of a still-pending `shell_pending` snapshot.
   - The excuse set `other_writes` = other sessions' explicit `turn_writes` / `prev_turn_writes` (their `turn_shell_writes` are NOT read) plus `_other_live_session_paths`.
   - A change is foreign when its key is in `other_writes` and NOT in `mine_explicit`. A shell-only claim no longer blocks the excuse.
   - Everything else is unchanged: an untraced change (no session recorded it) still counts; a path this session wrote with a file tool still counts even if another session also wrote it.
4. Legacy traces: when `turn_writes` is absent the Stop branch keeps today's behavior (the existing `isinstance(writes, list)` guard). A trace without `turn_shell_writes` reads it as `[]`.

## 3. Tests (`tests/test_gates_traceability.py`, the Stop write-attribution class)
Written first; the new ones must fail at HEAD.
- `test_foreign_write_during_own_shell_command_is_excused` (REQ-4): A prompt; A PreToolUse `run_command`; B explicit write `src/x.py`; A PostToolUse `run_command`; A Stop: no denial for `src/x.py`.
- `test_foreign_live_issue_path_during_own_shell_is_excused`: same overlap, but B's change is known only through a live bound issue of another session (`_other_live_session_paths`), not through B's trace: no denial.
- `test_own_shell_write_still_counts`: A's shell writes `src/sh.py`, no other session claims it: denied (guards against a new bypass).
- `test_untraced_change_during_own_shell_still_counts`: a write nobody records lands inside A's shell window: denied.
- `test_other_sessions_shell_diff_does_not_excuse`: B's shell window captures A's explicit write `src/mine.py`; A Stop still denies `src/mine.py`.
- Existing tests (`test_stop_counts_only_this_sessions_writes`, `test_path_written_by_both_sessions_counts`, `test_change_recorded_by_another_session_is_excused`, the same-second and new-turn cases) must pass unchanged.

## 4. Docs
- `docs/topic--runtime-hooks-and-gates.md`: one paragraph under the Stop / `require-plan-approval` section on how shell writes are attributed and when another session's write is excused.

## 5. Steps
1. `along start shell-snapshot-steals-foreign-writes` once the user says to begin.
2. Add the tests from section 3; run them; confirm the new ones fail at HEAD for the stated reason.
3. Implement section 2.
4. Run `tests/test_gates_traceability.py`, the hook tests, then `python .along/scripts/test.py`.
5. Update the doc (section 4); `along sanitize` on changed files.
6. `/along-commit`, then `along wrap shell-snapshot-steals-foreign-writes --summary "..." --no-decisions`.

## 6. Out of scope
- Snapshot attribution for other runtimes' shell tools beyond the names already handled in the shell branch.
- The previously acknowledged denials `d-151ee7` and `d-0b6c29` stay as recorded.
