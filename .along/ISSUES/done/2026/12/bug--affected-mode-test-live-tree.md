---
protocol: along
protocol_version: "4.9.1"
slug: affected-mode-test-live-tree
type: bug
status: done
completed: 2026-12-25
priority: medium
created: 2026-12-24
updated: 2026-12-25
agent: claude-code
tags: [tests, flaky, hermetic, test-runner]
blocked_by: []
related: []
plan_status: approved
---

# Affected-mode runner test fails when the checkout changes during its nested run

## Problem

`tests/test_test_runner.py::TestTestRunnerSubprocessExecution::test_affected_mode_runs_subset_for_changed_test_and_probe` is flaky under load and when other work runs in the same checkout.

The test spawns the real `.along/scripts/test.py` in `ALONG_TEST_MODE=affected` against the live repository. The affected set always includes `GUARD_TESTS` (`tests/test_alongkit.py`, `tests/test_zz_hermetic_suite.py`). `test_zz_hermetic_suite` snapshots `git status --porcelain -u` of the whole checkout at import time and compares it again in `test_01_working_tree_is_unchanged_by_the_suite`. Any edit to the checkout between the two snapshots (another agent session, an editor, the user) makes the nested run exit 1, and the outer test fails on `assertEqual(res.returncode, 0)`.

The nested run is sequential (7 targets, `AFFECTED_XDIST_THRESHOLD` is 8). It takes about 17 s idle and up to 45 s under load. A longer run gives a wider window for a concurrent write. The whole-tree checks in `tests/test_alongkit.py` (for example `TestNoDuplicateHelpers`) depend on the live tree in the same way. Session logs of 2026-12-18 and 2026-12-19 record this test failing for that reason.

Reproduced on 2026-12-24: a full suite ran while this test looped. Iteration 9 failed with `appeared: .along/ISSUES/debt--unify-lifecycle-decisions.md [ M]` after a concurrent session edited that issue. The full run failed on the same path.

Direction: test the affected-mode mapping in-process through `_resolve_affected_tests`. If a subprocess smoke test is still wanted, run it against a hermetic fixture copy (`tests/hermetic.py`), not the live checkout. Leave the working-tree comparison to the outer run only.

## Requirements
- REQ-1: The affected-mode test MUST NOT run whole-tree guard tests against the live checkout in a nested run.
- REQ-2: The affected-mode mapping (changed test, probe, issue file, guard tests, no full-suite fallback) MUST stay covered by a test.
- REQ-3: The test MUST pass when a file in the checkout changes while it runs.

## Acceptance Criteria
- [x] The nested run no longer runs `test_zz_hermetic_suite` or `test_alongkit` against the live checkout (REQ-1)
- [x] Mapping assertions preserved, in-process or on a hermetic fixture (REQ-2)
- [x] Verified by editing a tracked file while the test runs (REQ-3)
- [x] Automated tests passing
