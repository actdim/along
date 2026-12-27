---
protocol: along
protocol_version: "4.9.1"
slug: killed-agent-recorded-done
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [daemon, runner, linux, flaky]
blocked_by: []
related: []
---

# A killed agent run can be recorded as done on POSIX

## Problem
One of two full suite runs on Linux (Python 3.13) failed in `tests/test_daemon_subprocess_pool.py::TestCancelKillsWholeTree::test_sidecar_written_and_kills_agent_tree_without_worker` with `AssertionError: 'done' != 'fail'`. The test passed eight times in a row when run alone.

Likely cause, read from the code: `proc.is_pid_alive` reaps the process with `os.waitpid` (`reap_child`, `scripts/alongkit/proc.py:490` and `:553`). `kill_process_tree` and the test call it with a bare pid while another thread of the same process waits for that child through `subprocess.Popen`. When `is_pid_alive` reaps first, the exit status is lost to `Popen`, `wait()` returns 0, and the runner records the outcome `done`. A minimal script confirms that `Popen.wait()` returns 0 after a foreign `waitpid` on a killed child. The race itself was not traced in the failing run.

It affects runs whose agent is cancelled from the process that started it.

## Requirements
- REQ-1: `proc.is_pid_alive` MUST NOT reap a child process that a `subprocess.Popen` object of the same process still waits for.
- REQ-2: A run whose agent process was killed MUST be recorded with an outcome other than `done`.

## Acceptance Criteria
- [ ] A test that forces `is_pid_alive` to run before `Popen.wait()` gets the outcome `fail`.
- [ ] The cancel test passes 50 times in a row on Linux.
- [ ] Automated tests passing
