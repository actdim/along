---
protocol: along
protocol_version: "4.9.1"
slug: session-create-flag-standardization
type: debt
status: open
priority: low
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# along session create still binds -s to --summary and -m to --milestone

## Problem
`bug--cli-flag-collision-and-bootstrap` asked for one flag meaning across `along session` commands (`-m` = summary, `-s` = status). Only `session wrap` follows it. `along session create` still binds `-s` to `--summary` and `-m` to `--milestone` (`scripts/alongkit/commands/session.py` lines 142, 146 and the second parser near line 415). Found by the 2026-12-22 AC backfill.

## Requirements
- REQ-1: All `along session` subcommands MUST give `-m` and `-s` the same meaning.
- REQ-2: The change MUST keep the long flags working and document any short-flag change in CHANGELOG.

## Acceptance Criteria
- [ ] `session create` and `session wrap` share the short-flag mapping; a test asserts it.
- [ ] Automated tests passing
