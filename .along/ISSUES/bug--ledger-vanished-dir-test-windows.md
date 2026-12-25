---
protocol: along
protocol_version: "4.9.1"
slug: ledger-vanished-dir-test-windows
type: bug
status: open
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [ci, windows, regression]
blocked_by: []
related: [task--release-v5-0-cut]
milestone: v5.0.0-agent-run-protocol-and-observability
---

# test_vanished_between_check_and_open fails on Windows CI: append_event returns a record after its session dir vanished

## Problem
Blocks the v5.0.0 cut together with `bug--installer-current-test-env-dependent`: CI run 51832135434 (`e9cdab79`) is red on all three Windows legs. Last green Windows run: 51431321415 on `84817a4e` (2026-12-23).

`tests/test_session_ledger_dirs.py::LedgerDirTests::test_vanished_between_check_and_open` patches `builtins.open` so that opening `session.events_path(root, slug)` removes the session dir, marks the issue done and raises `FileNotFoundError`. It expects `session.append_event(...)` to return `None`. On Windows CI it returns the record (`{'kind': 'edit', 'path': 'src/a.py', ...}`), so the write went through a path or call the patch does not catch, or the vanished-dir branch now writes anyway. It passes on local Windows, alone and in the full suite.

Commits since the last green run that touch `scripts/alongkit/session.py`: `18545ccc` (`bug--hook-otel-export-noop`), `4928ea6c` and `162d16b8` (worktree context resolution), `c0b8ca5d` (archive by completion month).

## Requirements
- REQ-1: `append_event` MUST return `None` and write nothing when the session dir vanishes between the check and the open, on every platform.
- REQ-2: The cause MUST be identified among the commits above (or the runner environment) before the fix; the test is not edited to pass.

## Acceptance Criteria
- [ ] Cause identified and recorded in this issue.
- [ ] Windows legs of `tests.yml` green.
- [ ] Automated tests passing
