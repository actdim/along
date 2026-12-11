# Plan: orchestration-runner-reliability follow-up (REQ-1, REQ-4)

Execution Mode: Direct

## Scope & Architecture

This pass covers REQ-1 (state-lock timeout on the forged-approval Stop path) and REQ-4 (intermittent
test failure), plus the cheap part of REQ-2 (re-run the dashboard Vitest suite). It leaves open:
REQ-2 manual Windows cancel check with a real runtime (needs the operator) and REQ-3 (needs
`feat--explicit-runtime-config-and-cli` merged). The issue is wrapped with `--keep-open` for those.

Facts (checked 2026-12-11):
- `predicates.check_mutation_authorization`, Stop branch (`scripts/alongkit/hooks/predicates.py` ~1695-1730),
  revokes a forged approval with `session.update_state(...)`, which takes `session.state_lock` and raises
  `TimeoutError` after `STATE_LOCK_TIMEOUT_SECONDS` of contention.
- The exception is caught in `scripts/along_hook.py` (~line 443) and turned into DENY / exit 2 with the
  generic "Along Runtime Gate Error" message, so the Stop is blocked (not fail-open); but the binding
  approval is not revoked, no deny event is recorded, and the message does not explain the cause.
- `session.is_plan_approved` accepts either the binding approval or the bound blackboard's
  `plan_approved`; `save_binding` is not under `state_lock`.
- This is the only hook path that calls a `state_lock`-protected function (grep over `scripts/alongkit/hooks/`
  and `scripts/along_hook.py`); `append_event` / `record_event` are not locked.

Files: `scripts/alongkit/hooks/predicates.py`, `tests/test_autonomous_gate_profile.py`, and for REQ-4 the
test module or fixture that leaks state (identified in Step 2; product code only if the leak is a real bug).

## Steps

### Step 1: Lock timeout on the forged-approval Stop path (REQ-1)
- In the Stop branch, order the revocation so the unlocked parts happen first: revoke the binding approval
  (`plan_approved = False`, `approved_slug = None`, `save_binding`), append the `deny` ledger event, then
  call `session.update_state(... plan_approved=False)` inside `try/except TimeoutError`.
- On `TimeoutError`, return the PLAN_REQUIRED message extended with: the blackboard state is locked by
  another process (name the lock file from the exception), the binding approval was revoked, and the
  state revocation is retried on the next stop. The Stop stays blocked, so the next Stop re-runs the
  check and completes the state revocation once the lock is free.
- Tests in `tests/test_autonomous_gate_profile.py` (`TestApprovalRecordShellGuardAndRevocation`):
  new `test_stop_time_revocation_under_held_state_lock`: hold `session.state_lock` for the slug from
  another thread (or patch `update_state` to raise `TimeoutError`), run the Stop evaluation, assert a
  deny with the lock message, binding `plan_approved` False, a `deny` ledger event, and that
  `session.is_plan_approved` is False for the session once the lock is released and Stop is evaluated
  again. Existing `test_stop_time_revocation_of_forged_approval` and
  `test_stop_time_legitimate_approval_passes` must still pass unchanged.

### Step 2: Order-dependent failure (REQ-4)
- The failure is intermittent, not strictly order-dependent: the first full run on 2026-12-11 failed it,
  a second full run passed all 2252 tests, and it passes alone. Reproduce by repeating the module and the
  full run (loop until it fails, capturing the traceback); look first at timing-sensitive parts the test
  touches (`lifecycle.execute_wrap` with `no_commit`, the new `state_lock` stale/timeout handling, date
  rollover in `entities.today_iso`, shared `ALONG_HOME` / env).
- If it cannot be reproduced in 10 full runs, record that in the wrap summary and leave REQ-4 open
  instead of guessing a fix.
- Fix the leaked shared state (env var, cwd, module-level cache, lock or temp file) at its source,
  in the leaking test's setUp/tearDown or the fixture helper, so both tests are hermetic. Test
  assertions are not weakened.
- Verification: the reproduced failure no longer occurs in the repeated runs, and the full suite passes.

### Step 3: Verification and wrap
- `pnpm --dir packages/dashboard-ui run test` (REQ-2 cheap part).
- `python .along/scripts/test.py -q`, `along sanitize`, `along lint`.
- `along wrap orchestration-runner-reliability-followup --keep-open` with a summary naming the open items
  (manual Windows cancel check, REQ-3 after the runtime-config merge).

## Verification Plan
- `python .along/scripts/test.py tests/test_autonomous_gate_profile.py -q`
- `python .along/scripts/test.py -q` (full, deterministic)
- `pnpm --dir packages/dashboard-ui run test`
- `along sanitize`, `along lint`

## Risks
- Holding the lock from a thread in a test can be slow (10 s timeout): patch `STATE_LOCK_TIMEOUT_SECONDS`
  to a small value in the test.
- If the REQ-4 leak turns out to be in product code (for example a module-level cache in `session`), the
  fix stays minimal and is called out in the wrap summary.
