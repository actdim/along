---
protocol: along
protocol_version: "4.9.1"
slug: test-runner-affected-mode
type: debt
status: done
completed: 2026-12-16
priority: medium
created: 2026-12-12
updated: 2026-12-16
agent: claude-code
tags: [tests, verify]
blocked_by: []
related: []
plan_status: approved
---

# Repo test.py ignores ALONG_ATTRIBUTED_FILES and always runs the full suite

## Problem
With an issue verify policy `tests: affected`, `along test` passes `ALONG_TEST_MODE=affected` and the list of
changed files in `ALONG_ATTRIBUTED_FILES` (`alongkit/lifecycle.py`). This repository's `.along/scripts/test.py`
only records the mode and always runs the whole suite (about 6 minutes). Observed 2026-12-12 under
`spike--acp-runtime-hook-parity`: a change to two test files triggered 2257 tests.

The workaround is a manual `ALONG_TEST_MODE=affected python .along/scripts/test.py <test files>`, which the
Stop gate accepts, but the choice of files is then up to the agent.

## Requirements
- REQ-1: In `affected` mode `.along/scripts/test.py` MUST run only the tests that cover the attributed files:
  changed test files themselves, plus tests mapped from changed `scripts/` modules (graph impact or a
  module-to-test map), plus guard tests that scan the whole tree (for example `tests/test_alongkit.py`).
- REQ-2: When a changed file cannot be mapped, the runner MUST fall back to the full suite and say why.

## Acceptance Criteria
- [x] `along test` under an `affected` policy runs a subset when only test or probe files changed.
- [x] Fallback to the full suite is printed with the unmapped file.
- [x] Affected tests pass.
