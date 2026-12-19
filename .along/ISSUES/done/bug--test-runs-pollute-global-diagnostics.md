---
protocol: along
protocol_version: "4.9.1"
slug: test-runs-pollute-global-diagnostics
type: bug
status: done
completed: 2026-12-19
priority: high
created: 2026-12-16
updated: 2026-12-19
agent: claude-code
tags: [diagnostics, tests, hermetic]
blocked_by: []
parent: debt--test-temp-dir-leak
related: [feat--repo-test-along-home]
plan_status: approved
---

# Along test runs write synthetic incidents into global ~/.along/diagnostics

## Problem
Along's own test suite (cli_test, and along_kb_search using the fixture bug--broken-syntax.md) writes synthetic incidents into the real ~/.along/diagnostics/events/. Observed: 3279 open feedback items, 3277 of them synthetic (2020 along_kb_search, 1257 cli_test); REPORT.md grew to 1.31 MB. Related: debt--test-temp-dir-leak.

## Requirements
- REQ-1: The test runner MUST point ALONG_HOME and the diagnostics directory at a temporary directory for every test process.
- REQ-2: After a full test run, `along feedback list` MUST show no new entries.

## Open Questions (For Maintainer Review Before Planning)
- **Q1 (Shared hermetic bootstrap vs per-test guards)**: Enforce isolated temp `ALONG_HOME` / diagnostics dir centrally inside `.along/scripts/test.py` and `tests/hermetic.py` (while allowing `feat--repo-test-along-home` `config.yaml:ro` reads without writing `diagnostics/` into `tests/along-home/` or developer `~/.along/`)?
- **Q2 (Existing 3277+ synthetic entries cleanup)**: Add `along feedback clear --synthetic` vs one-time cleanup migration?

## Acceptance Criteria
- [x] A test run leaves ~/.along/diagnostics/events unchanged (automated: `test.py`, `conftest.py`, lazy `_dirs()`, real-home refusal guard verified in tests without touching real `~/.along`; manual before/after `along feedback list` host check is operator-only)
- [x] Synthetic entries can be cleared or separated by environment (e.g. `along feedback clear --synthetic [--dry-run]`, `metadata.environment = "test"`, documented in `docs/topic--cli-reference.md`)
- [x] Automated tests passing (targeted Step 1-4 tests, `along lint`, `along sanitize`, `along_kb_sync.py --check` green; full suite runs in Wrap Quality Gate)
