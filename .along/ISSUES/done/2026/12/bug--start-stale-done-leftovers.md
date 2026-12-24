---
protocol: along
protocol_version: "4.9.1"
slug: start-stale-done-leftovers
type: bug
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [hooks, closeout, regression]
blocked_by: []
related: [bug--stop-hook-uncommitted-false-positives, bug--wrapped-work-left-uncommitted]
plan_status: approved
---

# along start blocks on closed-issue leftovers that were committed after the issue closed

`along start <slug>` refuses to start while the working tree holds "uncommitted changes from
completed (wrapped) issue(s)" (`scripts/alongkit/commands/lifecycle.py`, block 1 before the
active-issue check). It decides that with its own copy of the old rule: a changed path counts
for a closed issue whenever the issue's session log names it.

`bug--stop-hook-uncommitted-false-positives` fixed that rule for the Stop hook and
`along session list` with `closeout.done_leftovers`: a path that was committed at or after the
issue's closing commit is someone's later work, not a leftover. `along start` still uses the
old rule, so the same false positive now stops the command instead of printing a warning.

Example: `feat--ci-job-selection` is closed and its log names
`docs/topic--setup-and-workflow.md`. The document was committed later under other issues. When
another session edits it, `along start <any-slug>` fails with
"Working tree has uncommitted changes from completed (wrapped) issue(s): feat--ci-job-selection"
and needs `--allow-dirty`, while `along session list` and the Stop hook report nothing.

## Requirements
- REQ-1: `along start` MUST NOT block on a closed issue's path that was committed at or after that issue's closing commit.
- REQ-2: `along start` MUST still block on a closed issue's path last committed before the closing commit, or on any match of a closed issue with no closing commit, unless `--allow-dirty` is passed.
- REQ-3: The closed issues `along start` blocks on MUST be the same set `along session list` reports as wrapped leftovers for the same tree (one helper, `closeout.done_leftovers`).

## Acceptance Criteria
- [x] Regression test: path committed after the closing commit and dirty now -> `along start` succeeds (REQ-1). Evidence: `tests/test_start_guard.py` `test_path_committed_after_closing_does_not_block`, fails on the old code.
- [x] Control test: path last committed before the closing commit and dirty now -> `along start` fails with the wrapped-issues message; `--allow-dirty` passes (REQ-2). Evidence: `test_path_not_committed_since_closing_still_blocks` (closing commit left the path out); `test_start_blocks_on_wrapped_uncommitted_files` (no closing commit) unchanged and green.
- [x] The block uses `closeout.done_leftovers`; no second copy of the matching rule remains in `commands/lifecycle.py` (REQ-3). Evidence: both new tests compare the block with `closeout_status()["repository"]["wrapped"]`.
- [x] Automated tests passing. Evidence: full suite in the commit gate.
