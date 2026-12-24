---
protocol: along
protocol_version: "4.9.1"
slug: commit-deletions-dead-escalation
type: debt
status: done
completed: 2026-12-23
priority: low
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [commit, gates, cleanup]
blocked_by: []
related: [debt--gates-drop-command-parsing]
plan_status: approved
---

# along commit --paths refuses staged deletions; dead hook escalation chain

Two leftovers found while landing `debt--gates-drop-command-parsing` (2026-12-23).

## Problem

1. **`along commit --paths` and deletions.** `scripts/along_commit.py` stages with
   `git add -- <paths>`. A path deleted with `git rm` is in neither the index nor the working
   tree, so git fails with `pathspec '<path>' did not match any files` and the commit aborts.
   Leaving that path out of `--paths` does not help either: the foreign-staged check then
   refuses with "files staged before this call are outside --paths". The only way through was
   to unstage the deletions (`git reset -- <paths>`) and name them again.
2. **Dead escalation chain.** With the command classifier gone, nothing calls
   `hooks/escalation.route_escalation`. What only it used is dead too:
   `record_escalation_outcome`, the handler registry (`set_escalation_handler`,
   `get_escalation_handler`, `reset_escalation_handler`), `FileEscalationHandler`, and the
   handler registration in `scripts/along_hook.py` (~454-480). The file transport
   (`write_escalation_request`, `await_escalation_decision`, `withdraw_escalation`,
   `write_escalation_decision`, `list_escalations`) stays: ACP, the daemon and Telegram use it.

## Requirements
- REQ-1: `along commit --paths` MUST commit a path whose deletion is already staged when that path is named, without a pathspec error.
- REQ-2: `along commit --paths` MUST still abort with a git error for a named path that is unknown to the index, to HEAD and to the working tree.
- REQ-3: The hook layer MUST NOT keep `route_escalation`, `record_escalation_outcome`, the escalation handler registry, `FileEscalationHandler` or their registration in `along_hook.py`; the file transport functions MUST stay.

## Acceptance Criteria
- [x] Test: `git rm` a tracked file, `along commit --paths <it>` commits the deletion
- [x] Test: a deletion not yet staged (file removed from disk) commits the same way
- [x] Test: a misspelled path still aborts with the git error
- [x] Dead escalation symbols removed; their tests removed, transport tests kept; static search finds no caller
- [x] Docs mentioning the removed escalation routing updated
- [x] Automated tests passing
