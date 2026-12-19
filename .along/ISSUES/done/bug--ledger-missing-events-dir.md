---
protocol: along
protocol_version: "4.9.1"
slug: ledger-missing-events-dir
type: bug
status: done
completed: 2026-12-19
priority: medium
created: 2026-12-16
updated: 2026-12-19
agent: claude-code
tags: [ledger, sessions]
blocked_by: []
related: []
plan_status: approved
---

# Ledger write fails when .along/.session/<slug>/events.jsonl directory is missing

## Problem
Ledger writes to `.along/.session/<slug>/events.jsonl` fail with `[Errno 2] No such file or directory` when the session directory is missing or was purged. Observed in ledger_errors.json for compact-dark-bottom-nav-contrast and openobserve-wal-preallocation.

## Requirements
- REQ-1: The ledger writer MUST create the parent directory before appending.
- REQ-2: If the session was purged, the writer MUST skip the write with one notice, not record an error.

## Acceptance Criteria
- [x] Test: append into a missing session directory succeeds
- [x] Test: a purged session produces no ledger error
- [x] Automated tests passing
- [x] Automated tests passing
