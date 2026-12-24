---
protocol: along
protocol_version: "4.9.1"
slug: destructive-test-home-dependent
type: bug
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [tests, flaky]
blocked_by: []
related: []
plan_status: approved
---

# test_destructive_command 'rm -rf ~' depends on the ambient HOME/USERPROFILE

## Problem
`tests/test_destructive_command.py::TestRecursiveDeletes::test_outside_the_repository_is_held` checks that `rm -rf ~` is held as "outside the repository". `alongkit.hooks.deletion._target_problem` expands `~` with `os.path.expanduser`, which reads `USERPROFILE` (Windows) or `HOME`. When the test process has `~` pointing inside the temp dir (an isolated test home), the target counts as a temp path and passes, so the subtest fails. Seen on 2026-12-23: one full `python .along/scripts/test.py` run and one `along commit` test gate failed, the module alone and other full runs passed. The gate is right; the test leaves `~` to the environment.

## Requirements
- REQ-1: The test MUST pin `HOME` and `USERPROFILE` to a path outside both the fixture repository and the temp dir for the `rm -rf ~` case, so its result does not depend on the ambient environment.

## Acceptance Criteria
- [x] `rm -rf ~` is checked with `HOME`/`USERPROFILE` patched to a fixed outside path.
- [x] A subtest with `~` inside the temp dir would no longer affect the result (the patch wins).
- [x] Automated tests passing
