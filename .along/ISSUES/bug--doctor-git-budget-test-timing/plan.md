# Plan: bug--doctor-git-budget-test-timing

Execution Mode: Direct (test files only, no product code; REQ-2: `proc.git_budget` unchanged).

## Principle
A test may rely on a timeout *expiring* (the child sleeps far longer than the deadline: always true, however slow the machine). A test must not rely on a child *finishing or writing* within a short deadline. Where it does, either assert on the record of the code under test, or turn the deadline into a hang guard: large enough for any slow machine, still well below the hang it is meant to detect.

## Steps
1. `tests/test_doctor_git_budget.py`
   - `test_budget_circuit_breaker`: drop the marker-line count. Wrap `subprocess.Popen` (`mock.patch.object(subprocess, "Popen", wraps=subprocess.Popen)`, as `test_no_budget_no_change` already does) and assert exactly 3 git spawns: the 4th call is skipped without a spawn. Keep `timeout=0.2`, `budget.timeouts == 3`, 4th result 124 with `skipped: doctor git budget exhausted`, last failure `skipped`, and 3 `timeout` entries in `budget.failures`.
   - `test_budget_times_out_git_and_returns`: `elapsed < 5.0` becomes `< 20.0` (the fake sleeps 30 s, so a missing timeout still fails).
2. `tests/test_handoff_entities.py::test_execute_run_timeout_persists_captured_output`: runner timeout 2 s -> 15 s (child sleeps 60 s, so the outcome is still `timeout`; Python start-up plus print fits on any machine).
3. `tests/test_update_and_hooks_hardening.py::test_along_hook_fail_open_on_non_along_workspace`: `timeout=5` -> `timeout=60` (hang guard; the assertion is the exit code).
4. `tests/test_acp_client.py::test_handshake_timeout`: `< 2.5` -> `< 15.0` (the fake agent hangs forever).
5. `tests/test_inference.py::test_health_200_503_and_refused`: `timeout=2.0` -> `timeout=15.0` for the two calls against the live local server (the refused-port call keeps `0.5`: refusal is immediate).

## Verify
- Stress: run the five tests 30 times (`pytest -n 8` over a repeated node list) while a full suite runs in parallel.
- 3 consecutive full-suite runs via `python .along/scripts/test.py`.

## Out of scope
- Timing assertions that are the feature under test and have not flaked (`test_anti_silent_fallback.py` 10 s fixture budget, runtime-adapter kill tests with 10-15 s bounds against 20-30 s sleeps).
