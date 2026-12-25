---
protocol: along
protocol_version: "4.9.1"
slug: link-gate-append-only-conflict
type: bug
status: in-progress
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
`along version-bump 5.0.0 -c` (2026-12-25) aborted in its strict Markdown link gate: `.along/SESSIONS/2026/2026-10-09--inquiry-readonly-commands-blocked.md:52 -> [shellparse.py](../../../scripts/alongkit/hooks/shellparse.py) (target missing on disk)`. The file was deleted by `debt--gates-drop-command-parsing`.

The record cannot be fixed: changing that line is refused by `[gate: session-record-append-only]` ("removes a Blackboard Record line (append-only) ... a record is only ever appended to"). The routine pre-commit link check passes (non-strict); only the release gate is strict. So any session record that links a file later removed makes every release fail until someone bypasses a gate.

## Requirements
- REQ-1: The strict release link gate MUST NOT fail on a broken link on an append-only line of a session log (inside a `## Blackboard Record` section, the lines `gitgates.record_line_numbers` protects); it reports such links as a notice.
- REQ-2: Every other broken link MUST still fail the strict gate, including links in the editable sections of a session log (Summary and the rest), docs, README and issues.

## Acceptance Criteria
- [ ] `along version-bump` passes the link gate with the 2026-10-09 record unchanged.
- [ ] A broken link in a `docs/topic--*.md` still fails the strict gate (test).
- [ ] Automated tests passing
