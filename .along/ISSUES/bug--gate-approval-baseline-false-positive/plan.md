# Plan: Stop gate judges a plan approval by the slug that was approved, not the turn's baseline slug

Execution Mode: Direct
Order: 2
Depends on: none (Order 1 `debt--issues-md-budget-overflow` touches only `entities/projections.py`)
Touches: scripts/alongkit/hooks/predicates.py, scripts/alongkit/session.py, tests/test_autonomous_gate_profile.py

## Problem & Root Cause (verified in code)

1. Baseline: `predicates.record_tool_activity()` (UserPromptSubmit block, ~lines 785-799) stores
   `trace["approval_baseline"] = {slug, binding_approved, state_approved, ledger_approves}` where `slug` is the
   issue bound at the user's message and `ledger_approves` counts `kind == "approve"` events in THAT slug's ledger
   (`session.load_events(repo_root, slug)`, always with `repo_root`, never the issue's context).
2. Approve flow: `along plan approve B` (`commands/lifecycle.py` ~lines 647-720) calls
   `session.set_session_phase(ctx, "execution", slug=B, plan_approved=True)`, which calls
   `session.bind_session(repo_root, B, key, approved=True)` (`session.py` ~lines 1007-1008): the binding is
   REBOUND to B with `plan_approved: true`, `approved_slug: B`. The `approve` event goes to B's ledger
   (`lifecycle.py` ~line 718).
3. Stop: `predicates.check_mutation_authorization()` (Stop branch, ~lines 1827-1870) compares the CURRENT binding
   flag (now B's) with the baseline of A and counts approve events in A's ledger only. `binding_forged` is true,
   `ledger_grew` is false, so it revokes: clears the binding, appends `deny` "forged plan approval revoked" to A's
   ledger, calls `session.update_state(repo_root, A, phase="planning", plan_approved=False)` and names A in the
   message. All three effects hit the wrong issue (REQ-4, REQ-5).
4. Secondary weaknesses of the same block: counting approve events breaks when `session._compact_events()`
   (~line 1273, keeps the last `EVENTS_MAX`) drops old approve events; and `load_state(repo_root, ...)` ignores the
   binding's subproject context (`session.binding_context`).
5. Carry case that the fix must keep working: an ExitPlanMode approval of A followed by `along start B` in the same
   turn carries the approval to B through `bind_session()` (carry branch ~lines 453-456,
   `_exit_plan_approval_current`), but no `approve` event is written to B's ledger (`lifecycle.py` ~line 286 appends
   one only when B's own plan is `ready`). Judging by B's ledger alone would turn this legitimate carry into a
   false "forged" verdict.

## Design / Decisions

- D1. Judge each approval record by its own slug and its own ledger:
  - binding check: judged slug = `binding["approved_slug"] or binding["slug"]`, context =
    `session.binding_context(repo_root, binding)`.
  - state check: the baseline slug's `state.json` (as today), in the baseline's context.
- D2. Evidence of a legitimate approval = an `approve` event in the judged slug's ledger with `ts >= turn_start`,
  where `turn_start` is recorded in the baseline (new key `turn_start`, from `session.last_user_prompt_at`). A
  timestamp comparison replaces the count, so ledger compaction cannot hide an approval. Baselines written by the
  old code (no `turn_start`) fall back to the old count comparison for the same slug only.
- D3. Re-keying (REQ-3) happens at Stop: the judged slug is read from the binding at Stop time; a binding whose slug
  changed within the turn starts from "not approved at turn start" for the new slug (it was not bound then), so a
  flip is legitimate only with D2 evidence. No hook-side code runs during `along start`, so re-keying in the CLI
  would need the CLI to write the hook trace; Stop-time re-keying avoids that coupling.
- D4. The carry branch of `session.bind_session()` writes the evidence it creates: when it moves an ExitPlanMode
  approval to a new slug that has a blackboard, it appends `approve` to that slug's ledger with
  `extra={"via": "exit-plan-mode", "note": "carried from <old slug>"}` (`via` and `note` are already in
  `EVENT_EXTRA_FIELDS`). The approval itself was given by the user through the runtime dialog; this only records
  where it went.
- D5. A revocation touches only the slug it judged: binding cleared only for a forged binding, `deny` event and
  `update_state(..., phase="planning", plan_approved=False)` only for that slug and context. The message names it.
- D6. The existing lock-timeout behaviour (`task--orchestration-runner-reliability-followup` REQ-1: binding first,
  then state under the lock, retry on next Stop) is kept unchanged inside the helper.

Function ownership across the gate plans (Orders 2-6): this plan owns the UserPromptSubmit baseline block of
`record_tool_activity` and the forged-approval block of the Stop branch of `check_mutation_authorization`, which it
extracts into a new helper `_revoke_forged_approval()`. Order 5 adds a separate Stop branch to
`record_tool_activity`; Order 6 changes only the message tail of `check_mutation_authorization` (~lines 1942-1972).

## Steps

### Step 1: Record turn start and context in the baseline
**Files**: scripts/alongkit/hooks/predicates.py
- In `record_tool_activity()` UserPromptSubmit block (~lines 785-799): take `(ctx, slug)` from
  `session.resolve_bound(repo_root, trace_key)` (fall back to `resolve_active_session` + `repo_root` as today) and
  store `{"slug", "ctx", "turn_start", "binding_approved", "state_approved", "ledger_approves"}`; `turn_start` is the
  stamp `session.record_user_prompt` just wrote (use its return value, not a second clock read).
- Store `ctx` relative to `repo_root` (POSIX) so traces stay portable; resolve it back with `os.path.join`.

### Step 2: Extract and fix the forged-approval check
**Files**: scripts/alongkit/hooks/predicates.py
- New helper `_approved_since(ctx, slug, turn_start, baseline_count=None) -> bool`: True when
  `session.load_events(ctx, slug)` holds `kind == "approve"` with `ts >= turn_start`; when `turn_start` is missing,
  compare the count with `baseline_count` (legacy traces).
- New helper `_revoke_forged_approval(repo_root, trace_key, approval_bl) -> Optional[str]` replacing the inline
  block (~lines 1828-1870):
  1. Binding check: if the binding is approved now and (the judged slug differs from the baseline slug, or the
     baseline said `binding_approved: false`) and not `_approved_since(judged ctx, judged slug, ...)` -> forged.
  2. State check: if the baseline slug's state is approved now, was not at baseline, and not
     `_approved_since(baseline ctx, baseline slug, ...)` -> forged.
  3. Revoke only what was forged, for its own slug and context (D5), keep the lock-timeout message path (D6), and
     name the revoked slug in the message (REQ-4). When both checks fire for different slugs, name both.
     Message text stays the current one (predicates.py ~lines 1856-1869) with only the slug part changed:
     `f"PLAN_REQUIRED [gate: require-plan-approval]: the plan for {names} was marked approved this turn without
     'along plan approve' or the user's plan-mode approval; "` where `names` is `'B'` or `'A', 'B'` (single-quoted,
     comma-separated, sorted); the two tails ("the approval was revoked. Ask the user to approve the plan." and the
     lock-timeout tail) are unchanged. Return type stays `Optional[str]` (None = nothing forged).
- `check_mutation_authorization()` calls the helper where the block was; nothing after it changes.

### Step 3: Record the carried approval
**Files**: scripts/alongkit/session.py
- In `bind_session()` carry branch (~lines 453-456), after `save_binding`: when `carried_plan` is set or the carry
  branch ran, and `load_state(repo_root, slug)` exists, `append_event(repo_root, slug, key, "approve",
  extra={"via": APPROVED_VIA_EXIT_PLAN_MODE, "note": f"carried from {old_slug}"})`. Capture `old_slug` from the
  binding before line 464 overwrites it. No event when the carry does not happen.

### Step 4: Repro and regression tests
**Files**: tests/test_autonomous_gate_profile.py (class `TestApprovalRecordShellGuardAndRevocation`, line 630, next to
`test_stop_time_legitimate_approval_passes`, line 868)
- Fixture (hermetic, reuse the class `setUp`/`tearDown`): `make_repo_fixture(prefix="along-shell-guard-",
  with_docs=False)` temp repo, `mock.patch.dict(os.environ, CLEAN_ENV + ALONG_SESSION_ID)`, key
  `session.session_key("generic", "sess-shell-guard")`. For each slug write the ticket with `textio.write_text` and
  call `session.init_session(self.root, slug)` exactly as `test_stop_time_legitimate_approval_passes` does; drive the
  hooks through `HookEngine(config=hook_config.HooksConfig(profile="standard"), repo_root=self.root).evaluate(...)`
  with `HookEventType.USER_PROMPT_SUBMIT` then `HookEventType.STOP` events (`conversation_id="sess-shell-guard"`).
  Slugs: A = `baseline-a`, B = `approved-b`.
- `test_stop_accepts_approval_of_other_slug_same_turn` (acceptance 1): bind A unapproved, UserPromptSubmit, then the
  real CLI path for B (`session.set_session_phase(ctx, "execution", slug=B, plan_approved=True)` +
  `session.append_event(ctx, B, key, "approve")`, as `lifecycle.py` does), Stop -> allowed; binding approved for B;
  A's ledger has no `deny`; A's state unchanged (REQ-1, REQ-3, REQ-5).
- `test_stop_revokes_forged_flag_for_other_slug` (acceptance 2): bind A, UserPromptSubmit, write a binding with
  `slug: B, plan_approved: true` and no approve event anywhere, Stop -> denied, message names B, B's ledger gets the
  `deny`, A's ledger and state untouched (REQ-2, REQ-4, REQ-5).
- `test_stop_accepts_carried_exit_plan_approval`: bound A, UserPromptSubmit, `session.record_accepted_plan` (A),
  then `bind_session(..., B)` with B initialized -> Stop allowed; B's ledger has the carried `approve`.
- `test_stop_survives_ledger_compaction`: approve event present with `ts >= turn_start` after more than
  `EVENTS_MAX` older events -> allowed.
- Existing `test_stop_time_revocation_under_held_state_lock` and the forged-approval tests stay unchanged
  (acceptance 3).

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_autonomous_gate_profile.py tests/test_anti_silent_fallback.py tests/test_plan_approve_batch.py tests/test_lifecycle_hooks.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hooks_core.py tests/test_inquiry_gate.py -q`
- Full suite `python .along/scripts/test.py -q` before wrap (acceptance 4).
- After merge the installed copy under `~/.along/bin` must be refreshed (`/along-update`); note it in the wrap
  summary, do not touch the real home in tests.

## Requirement -> Step map

- REQ-1 -> Step 2 (binding judged by its own slug and ledger), Step 4 test 1.
- REQ-2 -> Step 2 (`_approved_since` with `turn_start`), Step 4 tests 2 and 4.
- REQ-3 -> Step 1 + Step 2 (Stop-time re-key, D3), Step 3 (carry evidence), Step 4 tests 1 and 3.
- REQ-4 -> Step 2.3, Step 4 test 2.
- REQ-5 -> Step 2.3 (D5), Step 4 tests 1 and 2.

## Risks & Edge Cases

- Loosening risk: a shell write that forges both the binding and a ledger `approve` line for B is accepted, exactly
  as a forged ledger line for A is accepted today; the gate never trusted the ledger more than this. Not widened.
- Clock: `turn_start` and event `ts` both come from `session._utc_now_iso()` on the same machine; ISO strings are
  compared as epochs via `session._iso_to_epoch`, not as strings.
- Runtimes without UserPromptSubmit write no baseline; the check is skipped as today.
- Subprojects: Step 1 stores the context, so a nested issue is judged in its own `.along/`.

## Commands (in order)

```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_autonomous_gate_profile.py -q
# expected: all pass, including the 4 new tests of Step 4
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_anti_silent_fallback.py tests/test_plan_approve_batch.py tests/test_lifecycle_hooks.py tests/test_hooks_core.py tests/test_inquiry_gate.py -q
# expected: all pass (no regression in other approval / Stop paths)
along lint scripts/alongkit/hooks/predicates.py scripts/alongkit/session.py tests/test_autonomous_gate_profile.py
# expected: no findings
along sanitize
# expected: no typography findings
python .along/scripts/test.py -q
# expected: zero failures (acceptance 4; failures not caused by this issue are filed, not fixed)
```

## Definition of done

- [ ] Acceptance 1: `test_stop_accepts_approval_of_other_slug_same_turn` passes (A baseline, `plan approve B`, Stop
      allowed, binding approved for B, A untouched).
- [ ] Acceptance 2: `test_stop_revokes_forged_flag_for_other_slug` passes (denial names B, revokes only B).
- [ ] Acceptance 3: existing `test_stop_time_revocation_under_held_state_lock`,
      `test_stop_time_legitimate_approval_passes` and the other forged-approval tests pass unmodified.
- [ ] Acceptance 4: `python .along/scripts/test.py -q` passes.
- [ ] `test_stop_accepts_carried_exit_plan_approval` and `test_stop_survives_ledger_compaction` pass.
- [ ] Wrap summary notes that `~/.along/bin` must be refreshed with `/along-update` (not done by tests).

## Decisions taken

- Q1: The carried approval (Step 3) does NOT set B's ticket `plan_status: approved`; it only records the `approve`
  event as evidence; ticket status stays as `along start` leaves it. (default, operator may override)
- Legacy baselines without `turn_start` use the old count comparison for the same slug only (D2). (default, operator
  may override)

## Do not

- Do not change the Stop branch outside the extracted forged-approval block; Order 5 (`bug--stop-hook-denial-loop`)
  owns the new Stop branch of `record_tool_activity`, Order 6 (`feat--plan-approval-denial-storm`) owns the message
  tail of `check_mutation_authorization`.
- Do not change `commands/lifecycle.py` (`along plan approve`) or the hook trace format beyond the new baseline keys
  `ctx` and `turn_start`.
- Do not edit existing tests to make them pass; do not touch the real `~/.along` or this repo's `.along/` in tests.
- Do not hand-edit projections or `plan_status` in ticket files.
