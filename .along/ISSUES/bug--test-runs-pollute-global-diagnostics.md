---
protocol: along
protocol_version: "4.9.1"
slug: test-runs-pollute-global-diagnostics
type: bug
status: open
priority: high
created: 2026-12-16
updated: 2026-12-16
agent: claude-code
tags: [diagnostics, tests, hermetic]
blocked_by: []
related: []
---

# Along test runs write synthetic incidents into global ~/.along/diagnostics

## Problem
Along's own test suite (cli_test, and along_kb_search using the fixture bug--broken-syntax.md) writes synthetic incidents into the real ~/.along/diagnostics/events/. Observed: 3279 open feedback items, 3277 of them synthetic (2020 along_kb_search, 1257 cli_test); REPORT.md grew to 1.31 MB. Related: debt--test-temp-dir-leak.

## Requirements
- REQ-1: The test runner MUST point ALONG_HOME and the diagnostics directory at a temporary directory for every test process.
- REQ-2: After a full test run, `along feedback list` MUST show no new entries.

## Acceptance Criteria
- [ ] A test run leaves ~/.along/diagnostics/events unchanged
- [ ] Synthetic entries can be cleared or separated by environment (e.g. `along feedback clear --synthetic`)
- [ ] Automated tests passing
- [ ] Automated tests passing
