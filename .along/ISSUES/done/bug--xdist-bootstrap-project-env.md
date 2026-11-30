---
protocol: along
protocol_version: "4.9.1"
slug: xdist-bootstrap-project-env
type: bug
status: done
completed: 2026-11-29
priority: low
created: 2026-11-27
updated: 2026-11-29
agent: antigravity
tags: [tests, bootstrap, windows]
blocked_by: []
related: []
plan_status: approved
---

# ensure_project_env test fails under xdist worker sys.argv

## Problem
When running the suite with `python .along/scripts/test.py -n=auto -q`, `pytest-xdist` workers set `sys.argv[0]` to `"-c"` instead of a file path on disk. `alongkit.bootstrap.ensure_project_env` returns early when `not os.path.isfile(script)`, causing `TestUpdateAndHooksHardening.test_ensure_project_env_reexecs_through_uv_project` (`tests/test_update_and_hooks_hardening.py`) to receive `command=None` under xdist even though all 23 tests in `test_update_and_hooks_hardening.py` pass standalone.

## Requirements
- REQ-1: `TestUpdateAndHooksHardening.test_ensure_project_env_reexecs_through_uv_project` (or `ensure_project_env`) MUST remain hermetic regardless of worker `sys.argv[0]` values during parallel test execution.

## Acceptance Criteria
- [x] `tests/test_update_and_hooks_hardening.py` passes both standalone and under `python .along/scripts/test.py -n=auto -q`
- [x] Automated tests in `tests/test_update_and_hooks_hardening.py` pass
