---
protocol: along
protocol_version: "4.9.1"
slug: doctor-git-budget-test-timing
type: bug
status: done
completed: 2026-12-22
priority: medium
created: 2026-12-21
updated: 2026-12-22
agent: claude-code
tags: [tests, flaky]
blocked_by: []
related: [feat--shared-checkout-branch-guard]
plan_status: approved
---

# test_budget_circuit_breaker flakes under full-suite load (0.2 s timeout shorter than cmd+python start-up)

## Problem
`tests/test_doctor_git_budget.py::DoctorGitBudgetTests::test_budget_circuit_breaker` fails in most full parallel runs (`python .along/scripts/test.py`) and passes when run alone. Seen 2026-12-19 (1 marker line of 3), 2026-12-20 and three times on 2026-12-21 (2 of 3), every time in an unrelated change set; it blocks the pre-commit test gate.

Cause: the test puts a fake `git` first on `PATH` (it must: a real `git` cannot be made to hang on demand, and the test checks that `proc.git_budget` times out a hanging git and opens the circuit after three timeouts). On Windows the fake is `git.cmd` -> `cmd.exe` -> `python fake_git.py`; the script writes its call marker only after interpreter start-up and `import subprocess`. The budget is `timeout=0.2`. Under full-suite load (about 24 xdist workers) `cmd` plus Python start-up often takes longer than 200 ms, so `proc` kills the process before the marker line is written. The test then counts fewer than 3 marker lines (`self.assertEqual(len(self._marker_lines()), 3)`, line 161) although the budget behaved correctly (three timeouts, fourth call skipped).

`test_update_and_hooks_hardening.py::test_along_hook_fail_open_on_non_along_workspace` showed the same load pattern once on 2026-12-21 (hook subprocess over its 5 s timeout; 0.17 s alone).

Sweep 2026-12-22 (operator: tests must hold on a slow CI machine): the same class appears wherever a test needs a child process to *finish* or *write something* within a short deadline. Timeouts the test expects to expire (the child sleeps far longer) are safe; deadlines a loaded machine can miss are not:
- `test_handoff_entities.py::test_execute_run_timeout_persists_captured_output`: runner timeout 2 s, child must start Python and print `partial-output` before it.
- `test_update_and_hooks_hardening.py::test_along_hook_fail_open_on_non_along_workspace`: `subprocess.run(..., timeout=5)` as a hang guard.
- `test_doctor_git_budget.py::test_budget_times_out_git_and_returns`: `elapsed < 5.0` (the fake sleeps 30 s, so a much looser bound still detects a hang).
- `test_acp_client.py::test_handshake_timeout`: `elapsed < 2.5` (the fake agent hangs forever).
- `test_inference.py::test_health_200_503_and_refused`: `health(timeout=2.0)` against a local server must answer in time.

## Requirements
- REQ-1: The circuit-breaker test MUST assert the budget's own record (`budget.timeouts == 3`, the fourth call returns 124 with `skipped: doctor git budget exhausted`, three spawn attempts) instead of marker lines written by the child after start-up, or use a timeout that covers process start-up under load.
- REQ-2: The fake git MUST stay (a real git cannot hang on demand); the fix MUST NOT change `proc.git_budget` behaviour.
- REQ-3: Every test in the sweep list MUST either assert on what the code under test records (not on what a child writes after start-up) or use a deadline that is a hang guard (at least 10x the normal duration) while still failing on a real hang.
- REQ-4: The fixed tests MUST pass under artificial load: 30 repetitions in parallel with the full suite running, plus 3 consecutive full-suite runs on Windows.

## Acceptance Criteria
- [x] Circuit-breaker test asserts on the budget record and on spawn attempts, not on child-written markers.
- [x] The sweep-list tests use hang-guard deadlines or deterministic assertions.
- [x] Stress run (30x the six tests, 6 workers, alongside full-suite runs) and 3 consecutive full-suite runs green on Windows (2026-12-22: 2851 passed each, plus a fourth run in the commit gate).
- [x] Automated tests passing
