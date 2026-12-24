---
protocol: along
protocol_version: "4.9.1"
slug: entity-deletion-gate-quoted-text
type: bug
status: superseded
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [gates, false-positive]
blocked_by: []
related: []
superseded_by: debt--gates-drop-command-parsing
---

# entity_deletion_protection holds a command whose quoted argument mentions rm -rf next to an issue path

## Problem
On 2026-12-23 `along commit "... for the rm -rf ~ case ..." -i destructive-test-home-dependent --paths ... .along/ISSUES/bug--destructive-test-home-dependent.md ...` was denied by [gate: entity-deletion-protection]. Nothing was being deleted: `rm -rf` was text inside the quoted commit message, and the issue path was a `--paths` argument of `along commit`. The denial (`d-bc6694`) then blocked `along wrap` of that issue.

## Cause
`scripts/alongkit/hooks/predicates.py::check_entity_deletion_protection` (shell branch): a segment is held when `_ENTITY_DIR_PATTERN` and `_SHELL_DELETION_CMD_RE` both match anywhere in the segment text and any word is a protected entity path. The delete verb is not required to be the segment's command, and quoted words are searched like any other text.

## Requirements
- REQ-1: The shell branch MUST hold a segment only when its command (first word, after env assignments / `sudo`-like wrappers the gate already knows) is a delete command and a protected entity path is one of that command's arguments.
- REQ-2: A delete verb or entity path that appears only inside a quoted argument of another command MUST NOT hold the segment.
- REQ-3: Existing true positives (`rm .along/ISSUES/x.md`, `Remove-Item ...`, `del ...`, `git rm ...`) MUST still be held.

## Acceptance Criteria
- [x] Test: `along commit "... rm -rf ~ ..." --paths .along/ISSUES/bug--x.md` is allowed
- [x] Test: the existing deletion cases are still held
- [x] Automated tests passing
