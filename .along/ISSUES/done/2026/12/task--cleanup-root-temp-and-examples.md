---
protocol: along
protocol_version: "4.9.1"
slug: cleanup-root-temp-and-examples
type: task
status: done
completed: 2026-12-04
priority: low
created: 2026-12-04
updated: 2026-12-04
agent: antigravity
tags: [cleanup, webdev]
blocked_by: []
related: []
plan_status: approved
---

# Remove root temp dirs and move dashboard webdev example into tests/fixtures/webdev

Remove 61 leftover empty `along-issue-plans-*` and `along-test-*` temp directories from the repository root and move the Along Dashboard webdev smoke scenario and runner script out of top-level `examples/` into `tests/fixtures/webdev/`.

## Requirements
- REQ-1: Repository root MUST NOT contain leftover `along-issue-plans-*` / `along-test-*` directories or a top-level `examples/` directory.
- REQ-2: `tests/fixtures/webdev/webdev-dashboard-test.yaml` and `tests/fixtures/webdev/run_dashboard_browser_test.py` MUST resolve paths relative to the repository root and remain runnable.

## Acceptance Criteria
- [x] All 61 empty `along-issue-plans-*` and `along-test-*` directories removed from repo root.
- [x] `examples/webdev-dashboard-test.yaml` and `examples/run_dashboard_browser_test.py` moved to `tests/fixtures/webdev/` with updated paths, and `examples/` removed.
- [x] Scoped webdev tests pass cleanly.
