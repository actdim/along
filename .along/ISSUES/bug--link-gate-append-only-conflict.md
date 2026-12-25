---
protocol: along
protocol_version: "4.9.1"
slug: link-gate-append-only-conflict
type: bug
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [gates, release]
blocked_by: []
related: [task--release-v5-0-cut, debt--gates-drop-command-parsing]
---

# Release link gate fails on a removed file named in an append-only session record that may not be edited

## Problem
`along version-bump 5.0.0 -c` (2026-12-25) aborted in its strict Markdown link gate: `.along/SESSIONS/2026/2026-10-09--inquiry-readonly-commands-blocked.md:52 -> [shellparse.py](../../../scripts/alongkit/hooks/shellparse.py) (target missing on disk)`. The file was deleted by `debt--gates-drop-command-parsing`.

The record cannot be fixed: changing that line is refused by `[gate: session-record-append-only]` ("removes a Blackboard Record line (append-only) ... a record is only ever appended to"). The routine pre-commit link check passes (non-strict); only the release gate is strict. So any session record that links a file later removed makes every release fail until someone bypasses a gate.

## Requirements
- REQ-1: The strict release link gate MUST NOT fail on links inside append-only records (`.along/SESSIONS/**`) whose target was removed after the record was written; it MAY report them as a notice.
- REQ-2: Links in documents that may be edited (docs, README, live issues) MUST still fail the strict gate when broken.
- REQ-3: Session records written from now on SHOULD name engine files as code paths rather than relative links, so a later removal cannot break them.

## Acceptance Criteria
- [ ] `along version-bump` passes the link gate with the 2026-10-09 record unchanged.
- [ ] A broken link in a `docs/topic--*.md` still fails the strict gate (test).
- [ ] Automated tests passing
