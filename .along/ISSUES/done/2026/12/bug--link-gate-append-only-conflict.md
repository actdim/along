---
protocol: along
protocol_version: "4.9.1"
slug: link-gate-append-only-conflict
type: bug
status: done
completed: 2026-12-25
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [gates, release]
blocked_by: []
related: [task--release-v5-0-cut, debt--gates-drop-command-parsing]
plan_status: approved
---

# Release link gate fails on a removed file named in an append-only session record that may not be edited

## Problem
`along version-bump 5.0.0 -c` (2026-12-25) aborted in its strict Markdown link gate: `.along/SESSIONS/2026/2026-10-09--inquiry-readonly-commands-blocked.md:52 -> [shellparse.py](../../../../../../scripts/alongkit/hooks/shellparse.py) (target missing on disk)`. The file was deleted by `debt--gates-drop-command-parsing`.

The record cannot be fixed: changing that line is refused by `[gate: session-record-append-only]` ("removes a Blackboard Record line (append-only) ... a record is only ever appended to"). The routine pre-commit link check passes (non-strict); only the release gate is strict. So any session record that links a file later removed makes every release fail until someone bypasses a gate.

## Requirements
- REQ-1: The strict release link gate MUST NOT fail on a broken link on an append-only line of a session log (inside a `## Blackboard Record` section, the lines `gitgates.record_line_numbers` protects); it reports such links as a notice.
- REQ-2: Every other broken link MUST still fail the strict gate, including links in the editable sections of a session log (Summary and the rest), docs, README and issues.

## Acceptance Criteria
- [x] The strict link check `along version-bump` runs (`along_kb_sync.py --check --strict`) passes with the 2026-10-09 record unchanged: 0 broken links, 1 notice for the record's `shellparse.py` link.
- [x] A broken link in a `docs/topic--*.md`, in an issue and in a session log's Summary still counts as broken (`test_17b2_append_only_record_links_are_history_not_broken`; `test_17b` unchanged and passing).
- [x] Automated tests passing: full suite 3113 passed, 24 skipped.
