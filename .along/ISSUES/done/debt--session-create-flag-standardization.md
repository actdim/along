---
protocol: along
protocol_version: "4.9.1"
slug: session-create-flag-standardization
type: debt
status: done
completed: 2026-12-22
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
- [x] `session create` and `session wrap` share the short-flag mapping; a test asserts it. Evidence: plan option A; `-s` removed from `--summary` in both `session create` parsers (`session.py:142,415`), so `-s` is `--status` everywhere; tests `tests/test_session_create.py::TestSessionShortFlags` (create rejects `-s`, `--summary` and `-m` milestone still work, every `"-s"` in `session.py` is `--status`); `test_11_session_wrap_short_flag_parity` unchanged and green. CHANGELOG Breaking entry and a short-flags note in `docs/topic--cli-reference.md` (REQ-2).
- [x] Automated tests passing. Evidence: `python .along/scripts/test.py -q`: 2856 passed, 24 skipped.
