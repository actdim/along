---
protocol: along
protocol_version: "4.9.1"
slug: ledger-missing-events-dir
type: bug
status: open
priority: medium
created: 2026-12-16
updated: 2026-12-16
agent: claude-code
tags: [ledger, sessions]
blocked_by: []
related: []
plan_status: needs-approval
---

# Ledger write fails when .along/.session/<slug>/events.jsonl directory is missing

## Problem
Ledger writes to `.along/.session/<slug>/events.jsonl` fail with `[Errno 2] No such file or directory` when the session directory is missing or was purged. Observed in ledger_errors.json for compact-dark-bottom-nav-contrast and openobserve-wal-preallocation.

## Requirements
- REQ-1: The ledger writer MUST create the parent directory before appending.
- REQ-2: If the session was purged, the writer MUST skip the write with one notice, not record an error.

## Acceptance Criteria
- [ ] Test: append into a missing session directory succeeds
- [ ] Test: a purged session produces no ledger error
- [ ] Automated tests passing
- [ ] Automated tests passing
