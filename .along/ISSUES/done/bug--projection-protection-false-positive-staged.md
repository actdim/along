---
protocol: along
protocol_version: "4.9.1"
slug: projection-protection-false-positive-staged
type: bug
status: done
completed: 2026-12-18
priority: high
created: 2026-12-16
updated: 2026-12-18
agent: claude-code
tags: [gates, projections, pre-commit]
blocked_by: []
related: [bug--projection-protection-nested-subprojects]
plan_status: approved
---

# projection_protection flags valid along issue sync output in staged mode (External Children)

## Problem
In staged mode the pre-commit projection_protection gate treats the `External Children:` rows that `along issue sync` writes into ISSUES.md as manual edits. Observed 2026-12-15 (commit 185eb51): a forced bypass with `--worktree clean` was needed.

### Related `along commit` defects (observed 2026-12-18)
A batch of per-issue `along commit -i <slug> --paths ...` calls was run where an issue's `blocked_by` named an issue
file not yet committed. The pre-commit gate rejected those commits, and two defects turned a correct rejection into a
wrong commit:
- **Report order**: `scripts/along_commit.py` prints progress to stdout and the gate report (`gitgates.format_report`)
  plus `_abort` message to stderr. Python buffers stdout when piped, so the reason appears ABOVE the progress lines;
  a caller reading the tail of the output sees "Staged issues verified" and exit 1 with no reason.
- **Index left staged after abort**: `along commit --paths` stages the named paths, then `_abort()` exits without
  restoring the index. The next `along commit --paths <other>` runs `git commit` on everything staged, so eight
  issues' files landed in one commit bound to another issue (`a41e50a2`, since split). This breaks
  [gate: commit-issue-binding].

## Requirements
- REQ-1: The pre-commit projection_protection gate MUST accept ISSUES.md output produced by `along issue sync` in staged mode.
- REQ-2: The gate MUST still reject a hand edit of a projection in staged mode.
- REQ-3: `along commit` MUST print the gate report and the abort reason after all progress lines, in the order they happen, also when stdout and stderr are piped.
- REQ-4: When `along commit` aborts, it MUST restore the index to its state before the call (unstage what it staged), and a commit run with `--paths` MUST contain only the named paths plus the projections it regenerates.

## Acceptance Criteria
- [x] Test: valid `along issue sync` output passes in staged mode
- [x] Test: a hand-edited projection is rejected in staged mode
- [x] Test: with piped output, the gate report is the last block of the output of an aborted `along commit`
- [x] Test: after an aborted `along commit --paths A`, the index equals its prior state; a following `along commit --paths B` commits only B
- [x] Automated tests passing
