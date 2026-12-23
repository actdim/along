# Plan: bug--start-stale-done-leftovers

Execution Mode: Direct

## 1. Problem
`along start` (`scripts/alongkit/commands/lifecycle.py`, block "1. Hard block if uncommitted
files from previously completed (wrapped) issues exist") matches changed paths against every
closed issue's attribution with its own loop. It does not check the issue's closing commit, so a
shared file that was committed after the issue closed and is now edited by someone else blocks
the command. The Stop hook and `along session list` already use `closeout.done_leftovers`,
which drops such paths (`bug--stop-hook-uncommitted-false-positives`).

## 2. Steps
1. In `commands/lifecycle.py`, replace the matching loop of block 1 with
   `closeout.done_leftovers(repo_root, done_attr, unattributed_candidates)`, keeping:
   - the hierarchy exclusion: closed issues that are members of the started issue's hierarchy
     (`_is_hierarchy_member`) are dropped from `done_attr` before the call;
   - the message, the 5-path cap, `--allow-dirty` and the `all_belong_to_issue` escape, unchanged.
2. Tests in `tests/test_start_guard.py`:
   - REQ-1: a closed issue with a closing commit `(refs #<slug>)`, its file committed again later
     under another issue and dirty now -> `along start` of a new issue succeeds without
     `--allow-dirty`;
   - REQ-2 control: a closed issue with a closing commit, its file last committed before that
     commit (closing commit did not include it) and dirty now -> blocked with the existing message;
     the existing `test_start_blocks_on_wrapped_uncommitted_files` (no closing commit) stays
     green unchanged;
   - REQ-3: in the REQ-1 and REQ-2 trees, the issues named in the block equal
     `closeout.closeout_status(root)["repository"]["wrapped"]`.
3. `docs/topic--runtime-hooks-and-gates.md` (or the doc that describes the start guard, found
   with `along kb search "allow-dirty"`): one sentence that the start guard uses the same
   leftover rule as `along session list`.

## 3. Out of scope
`along session close <done-issue>` (`closeout.py`, the branch that looks up a done issue by name)
lists the issue's changed files when the user names that issue explicitly; it is not a block and
stays as is.

## 4. Verification
- `tests/test_start_guard.py`, `tests/test_stop_hook_false_positives.py`,
  `tests/test_session_records.py` green; the new REQ-1 test fails on the current code.
- `along lint`; full suite in the commit gate.

## 5. Risks
- A path committed after closing but still unfinished work of the closed issue no longer blocks
  `along start`. Same trade-off as the Stop hook: a later commit of the path means the issue's
  work there was already committed.
