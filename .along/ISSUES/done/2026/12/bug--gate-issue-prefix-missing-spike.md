---
protocol: along
protocol_version: "4.9.1"
slug: gate-issue-prefix-missing-spike
type: bug
status: done
completed: 2026-12-12
priority: high
created: 2026-12-12
updated: 2026-12-12
agent: claude-code
tags: [gates, hooks]
blocked_by: []
related: [spike--acp-runtime-hook-parity]
plan_status: approved
---

# require-active-issue and subproject gates ignore spike issues

## Problem
`scripts/alongkit/hooks/predicates.py` locates an issue file by trying a hardcoded prefix list
`("feat--", "bug--", "debt--", "task--", "docs--", "")` in two places: the bound-issue check of
`[gate: require-active-issue]` and `_issue_frontmatter`. The list predates the `spike` type, which
`alongkit.entities.vocabulary.ISSUE_TYPES` already contains.

Effect (observed 2026-12-12 on `spike--acp-runtime-hook-parity`): a session bound to an in-progress spike with an
approved plan is denied every source edit with "Active session '<slug>' is not bound to an in-progress issue",
and `along start <slug>` does not help. `_issue_frontmatter` callers likewise see no front matter for spikes.

## Requirements
- REQ-1: Both lookups in `hooks/predicates.py` MUST derive the prefixes from `entities.vocabulary.ISSUE_TYPES`
  instead of a local list, so every issue type, including `spike`, is found.
- REQ-2: A regression test MUST show that a session bound to an in-progress `spike--<slug>` issue may edit a source
  file, and that the same session bound to an `open` spike is still denied.

## Acceptance Criteria
- [x] No hardcoded issue-prefix tuple remains in `scripts/alongkit/hooks/`.
- [x] Regression test for REQ-2 passes.
- [x] `python .along/scripts/test.py -q` passes (2254 passed).
- [x] Installed hooks refreshed (`install.ps1 -Target all`) so the fix takes effect for runtime sessions.
