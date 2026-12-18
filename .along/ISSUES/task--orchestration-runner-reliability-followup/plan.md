# Plan: orchestration-runner-reliability follow-up (revision 2: remaining work only)

Execution Mode: Direct
Order: 22
Depends on: none (all code prerequisites are merged; run it after the Step 0 gate fixes, Orders 1-6, so the session is not slowed by gate churn)
Touches: `tests/test_daemon.py`

## Status of the revision 1 plan (verified 2026-12-17 against code and git log)

| Item | Status | Evidence |
| :--- | :--- | :--- |
| REQ-1 lock timeout on the forged-approval Stop path | DONE | commit `ab55d6d1`; `scripts/alongkit/hooks/predicates.py` ~1840-1868 revokes the binding approval and appends the `deny` event before `session.update_state`, catches `TimeoutError` (~1862) and keeps the Stop blocked; test `TestApprovalRecordShellGuardAndRevocation.test_stop_time_revocation_under_held_state_lock` (`tests/test_autonomous_gate_profile.py:807`) |
| REQ-2 dashboard Vitest re-run | DONE | commit `ab55d6d1` summary: vitest 28/28 and typecheck pass; ticket acceptance box checked |
| REQ-2 manual Windows cancel check with a real runtime | OPEN | needs the operator; no code change |
| REQ-3 `--effort` passthrough after `feat--explicit-runtime-config-and-cli` | READY TO CLOSE | that feature is done (commit `049f9d8e`, 2026-12-14). Verified in code: `daemon._build_worker_command` (`scripts/alongkit/daemon.py` ~1468-1529) passes `--effort` for issue (~1492) and pipeline (~1521) runs; `commands/orchestrator.py` (~93, ~209) turns `--effort` into `overrides["effort"]`; `orchestration_profiles.resolve_orchestration_profile` (~896-930) fills role defaults from `service_config.resolve_operational_defaults` first and applies `overrides["effort"]` after, so the CLI value wins; `orchestrator.load_role_config` (~70-101) keeps a role's explicit effort. Existing tests: `tests/test_daemon.py:804` (`test_issue_worker_command_passes_effort`), `tests/test_orchestration_profiles.py` ~162-178 (effort override). Missing: a pipeline-run worker command test |
| REQ-4 intermittent DeepSeek telemetry test | WATCH | not reproduced in 10 full runs (2253 passed each, commit `ab55d6d1`); test still at `tests/test_runtime_adapters.py:1112`. No code change without a traceback |

The remaining work is tiny: one regression test for REQ-3 and one operator check.

## Problem & Root Cause (verified in code)
Only verification is left. REQ-3 asked to confirm that the runtime-config feature did not drop the
`--effort` override; the code path is intact (see the table), but only the issue-run worker command
is covered by a test, not the pipeline-run command built in the same function.

## Design / Decisions
- No product code changes. A missing test is added; nothing else is edited.
- REQ-4 stays a watch item: if the failure recurs, capture the traceback and file a separate `bug--`
  issue (the stay-in-scope rule), instead of guessing a fix under this ticket.

## Steps

### Step 1: Pipeline effort passthrough test (REQ-3)
**Files**: `tests/test_daemon.py`
- Next to `test_issue_worker_command_passes_effort` (~804), add `test_pipeline_worker_command_passes_effort`:
  `_build_worker_command({"kind": "pipeline", "pipeline": "team-loop", "slug": "some-task", "run_id": "run-e2",
  "overrides": {"effort": "high", "model": "m1"}})` and assert `--effort high` and `--model m1` follow
  `pipeline team-loop` in the command.
- Exact shape (same class and `self._daemon()` helper as the issue test at line 804; the pipeline branch is
  `daemon.py` lines 1498-1529):
  ```python
  def test_pipeline_worker_command_passes_effort(self) -> None:
      cmd = self._daemon()._build_worker_command(
          {"kind": "pipeline", "pipeline": "team-loop", "slug": "some-task", "run_id": "run-e2",
           "overrides": {"effort": "high", "model": "m1"}}
      )
      p = cmd.index("pipeline")
      self.assertEqual(cmd[p + 1], "team-loop")
      self.assertEqual(cmd[cmd.index("--effort") + 1], "high")
      self.assertEqual(cmd[cmd.index("--model") + 1], "m1")
      self.assertGreater(cmd.index("--effort"), p)
      self.assertEqual(cmd[cmd.index("--issue") + 1], "some-task")
  ```
- Hermetic: `self._daemon()` already builds the daemon over a temp repo fixture; no runtime is spawned.

### Step 2: Manual Windows cancel check (REQ-2, operator)
- The operator starts a pipeline run with a real runtime from the dashboard, stops it, checks with
  `tasklist` that no agent process of the run is left, that the card shows `cancelled`, and that the slug
  can be queued and run again. The result (pass or the observed failure) goes into the wrap summary.
- A failure is filed as a new `bug--` issue, not fixed here.

### Step 3: Wrap
- `along wrap orchestration-runner-reliability-followup --summary "..." --no-decisions` closes the issue
  when Step 2 passed; with `--keep-open` if the operator has not run Step 2 yet. REQ-4 is recorded as
  "watch, not reproduced" in the summary.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_daemon.py tests/test_orchestration_profiles.py -q`
- `along sanitize`, `along lint`

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 state-lock timeout handling | done in revision 1 (`ab55d6d1`) |
| REQ-2 Vitest re-run and manual Windows cancel check | Vitest done; manual check: 2 |
| REQ-3 `--effort` passthrough after the runtime-config merge | 1 (code verified, test added) |
| REQ-4 deterministic full suite | watch only (Step 3 summary); new issue if it recurs |

## Risks & Edge Cases
- The manual check needs a configured runtime on the host (`along config show`); per the settled config
  model it runs on the host inference config, no per-harness login.
- `feat--acp-runtime-bridge` (Order 23) changes how agents are launched and killed; running Step 2 before
  it gives a baseline for the one-shot runners.

## Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_daemon.py tests/test_orchestration_profiles.py -q`
   - expected: all pass, including the new `test_pipeline_worker_command_passes_effort`.
2. `along lint tests/test_daemon.py .along/ISSUES/task--orchestration-runner-reliability-followup/plan.md` - expected: clean.
3. `along sanitize` - expected: clean.
4. Operator only: Step 2 manual check on the Windows host.
5. `along wrap orchestration-runner-reliability-followup --summary "..." --no-decisions` (add `--keep-open` if Step 2
   was not run) - expected: session log written; issue closed only when Step 2 passed.

## Definition of done
- [x] AC "hermetic test: hooks/predicates.py handles TimeoutError ..." (REQ-1): already done in `ab55d6d1`; no change.
- [x] AC "pnpm test, typecheck and full suite pass" (REQ-2 Vitest part): already done in `ab55d6d1`.
- [ ] REQ-3: `test_pipeline_worker_command_passes_effort` passes next to `test_issue_worker_command_passes_effort`.
- [ ] AC "manual Windows check completed" (REQ-2 manual part): operator result recorded in the wrap summary; on failure
      a new `bug--` issue exists and this ticket stays open (`--keep-open`).
- [ ] AC "DeepSeek telemetry test passes in the full suite" (REQ-4): recorded as "watch, not reproduced" in the wrap
      summary; if it recurs, the traceback is attached to a new `bug--` issue. This box is ticked only by the operator.
- [ ] Commands 1-3 green.

## Decisions taken
- D1: Do not close the ticket without the manual Windows check; wrap with `--keep-open` until the operator has run
  Step 2, since `feat--acp-runtime-bridge` (Order 23) relies on the same cancel path. (default, operator may override)
- D2: REQ-4 stays a watch item; no speculative fix under this ticket. (default, operator may override)

## Do not
- Do not edit product code (`daemon.py`, `orchestrator.py`, `orchestration_profiles.py`, `hooks/predicates.py`).
- Do not edit `tests/test_runtime_adapters.py` (REQ-4) without a captured traceback; file a new issue instead.
- Do not run the manual Step 2 check yourself or tick its acceptance box; it needs the operator and a real runtime.
- Do not run `along wrap` without `--keep-open` unless the operator reported Step 2 as passed.
- Do not hand-edit projections.
