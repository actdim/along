---
protocol: along
protocol_version: "4.9.1"
slug: file-lock-permission-error-windows
type: bug
status: open
priority: medium
created: 2026-12-29
updated: 2026-12-29
agent: unknown
tags: [windows, locking, flaky]
blocked_by: []
related: []
---

# The state lock fails with PermissionError on Windows while another process releases it

## Problem
In CI on 2026-12-29 (Windows, Python 3.11) `tests/test_state_locking.py::TestSessionStateLocking::test_two_processes_lose_no_blackboard_update` failed: a worker process ended with `PermissionError: [Errno 13] Permission denied: ...\state.lock`, raised by `os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY)` in `textio.file_lock`. The same test passed on Windows with Python 3.12 and 3.13 in the same run.

Likely cause, read from the code: `file_lock` waits only on `FileExistsError`. While another process deletes the lock file, Windows can answer a create with "access denied" instead of "file exists" (delete pending), and the caller then fails instead of waiting. The race itself was not traced.

It can hit any two Along processes that change the same session state at once on Windows.

## Requirements
- REQ-1: `textio.file_lock` MUST retry until its timeout when creating the lock file fails with `PermissionError` on Windows.
- REQ-2: `textio.file_lock` MUST still raise when the folder is not writable, no later than its timeout.

## Acceptance Criteria
- [ ] A test in which the first create raises `PermissionError` and the second succeeds acquires the lock.
- [ ] A test in which every create raises `PermissionError` ends with an error within the timeout.
- [ ] Automated tests passing
