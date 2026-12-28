---
protocol: along
protocol_version: "4.9.1"
slug: subproc-pool-temp-leak-windows
type: bug
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-28
agent: claude-code
tags: [ci, windows, tests, flaky]
blocked_by: []
related: [task--release-v5-0-cut]
milestone: v5.1.0-language-ecosystem-expansion
plan_status: needs-approval
---

# test_daemon_subprocess_pool leaves its repo fixture behind on Windows CI, failing the leak check

## Problem
Twice on 2026-12-25 a Windows leg of `tests.yml` went red with every test passing, only because the post-run leak check of `.along/scripts/test.py` found a temp directory created through `tests/hermetic.py` still on disk:
- run 51849106645, Python 3.12 / windows-latest: `along-test-subproc-pool-hplfsfy0` (3113 passed);
- run 51859225384, Python 3.11 / windows-latest: `along-test-subproc-pool-98l_alb1` (3114 passed).
A rerun of the failed job passed both times; the other Windows legs on the same commit were green. The prefix comes from `tests/test_daemon_subprocess_pool.py` (`hermetic.make_repo_fixture(prefix="along-test-subproc-pool-", test=self)`), which starts real child processes and worktrees. The likely cause is a child process (or git) still holding a handle in the fixture when the cleanup runs, so the removal fails on Windows; not yet confirmed.

## Findings (2026-12-28)
Details and the way to a fix are in the plan next to this ticket.
- It happened a third time on 2026-12-27: run 52145692929, Python 3.11 / windows-latest, `along-test-subproc-pool-tan6zous` (3139 passed). Since 2026-12-19, 8 of 133 Windows legs left such a folder; five of them were hidden behind other failures.
- Confirmed on Linux: a run that is stopped just as its stage process starts can be reported as `cancelled` while that process keeps running (14 of 25 tries). The signal arrives between the start of the child and its registration. An agent has the same gap. So the defect is in the product, and the leaked folder is its symptom.
- Inferred for Windows, not confirmed: `taskkill /T /F` misses a child that starts while the tree is being killed, and that child keeps the fixture as its working directory.

## Requirements
- REQ-1: Every test in `tests/test_daemon_subprocess_pool.py` MUST end with no child process of its own alive and its repo fixture removed, on Windows as on Linux.
- REQ-2: The cause MUST be identified (which process or handle keeps the directory) before the fix; the leak check is not relaxed and the test not skipped.

## Acceptance Criteria
- [ ] Cause recorded in this issue.
- [ ] Repeated runs of the file on Windows leave no `along-test-subproc-pool-*` directory.
- [ ] Automated tests passing
