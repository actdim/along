# Plan: Stop denials stop feeding unresolved_gate_denial, consecutive Stops are bounded, Stop stays fast

Execution Mode: Role-Based
Order: 5
Depends on: bug--gate-approval-baseline-false-positive (Order 2: same module, `record_tool_activity` and the Stop branch of `check_mutation_authorization`; land 2 first, then rebase)
Touches: scripts/alongkit/hooks/predicates.py, scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/adapters/claude.py, scripts/alongkit/hooks/adapters/codex.py, scripts/alongkit/hooks/adapters/generic.py, scripts/alongkit/hooks/adapters/pi.py, tests/test_anti_silent_fallback.py, tests/test_autonomous_gate_profile.py

## Problem & Root Cause (verified in code)

1. Self-feeding loop. When any gate denies a Stop, `engine.HookEngine.evaluate()` (~lines 110-118) calls
   `predicates.record_gate_denial()`, which for `HookEventType.STOP` calls `_record_stop_denial()` (~lines
   533-578). That writes the denial to the activity trace (`stop_denials`) AND appends a ledger `deny` event with
   `tool: "Stop"`, `procedural: True` (~lines 567-578). `session.denial_status()` (`session.py` ~lines 1319-1360)
   returns every ledger `deny` with an id, so the Stop denial is "open" until a later `approve`.
   `check_unresolved_denials()` (~lines 2209-2237) holds every open denial from `session_denials()` with
   `ts >= turn_start`. Result, as in the ACP fixtures (`tests/fixtures/acp/claude/create-allow.ndjson`: `d-b9ff5b
   [test_before_stop] Stop`; `resume.ndjson`: `d-2aa415 [unresolved_gate_denial] Stop`): Stop 1 is denied by
   `test_before_stop`; the agent runs the tests; Stop 2 passes `test_before_stop` but `unresolved_gate_denial` holds
   the Stop 1 denial; Stop 2's own denial is recorded the same way; every next Stop is held by the previous one.
2. Bound. Only adapters that read `stop_hook_active` stop the loop: Claude (`claude.py` ~lines 175-190) and Codex
   (`codex.py` ~lines 326-329) answer the second Stop with a `systemMessage` "Not enforced again this turn"; dsh
   reads the flag (~line 246); generic/OpenCode/pi have no bound (`generic.py` `format_response` ~lines 330-334
   always exits 2 on deny).
3. Timeouts. The Stop path runs, per Stop: `check_test_before_stop()` computes `testruns.tree_hash()` (~line 2270)
   BEFORE its cheap timestamp checks; `tree_hash()` (`testruns.py` ~lines 66-85) runs `git rev-parse`, `read-tree`,
   `git add -A` into a temp index and `write-tree` over the whole repository (slow on large trees and submodules).
   `check_mutation_authorization()` Stop branch (~lines 1905-1912) loads EVERY activity trace in
   `.along/diagnostics/activity/` (234 files in this repository today) to find other sessions' `turn_writes`.
   OpenCode's hook timeout is 10 s.

## Design / Decisions

- D1. A Stop denial is not a tool-call denial (REQ-1). It keeps its own lifecycle in the activity trace
  (`stop_denials`, `along gates denials`, `along gates ack`, `along gates approve`), and its ledger record stays
  for history, but `check_unresolved_denials()` ignores ledger items with `tool == "Stop"`. Stop gates re-check their
  own condition on every Stop; holding a turn on the memory of an earlier Stop adds nothing.
- D2. `unresolved_gate_denial` never records its own Stop denial (`_record_stop_denial` returns early for that gate):
  its message only points at other denials.
- D3. A Stop that every gate allows settles this session's open `stop_denials` (state `resolved`, `via: "stop-passed"`)
  and appends a ledger `resolve` for each, so `session.denial_blockers()` (used by wrap/close) and
  `along gates denials` no longer show conditions that are already met.
- D4. Bounded consecutive Stops, engine-level, for every runtime (REQ-2, ticket Open Question): the engine counts
  consecutive denied Stops per session and turn (`trace["stop_streak"] = {"turn": turn_start, "count": n}`); the
  2nd consecutive denied Stop of a turn is returned as ALLOW with `notice = "[Along] Not enforced again this turn:
  <reason>"` and an audit entry with mode `stop-bound`. Same bound as Claude's and Codex's own `stop_hook_active`
  (one forced continuation). The streak resets on a new user message or a passing Stop. Constant
  `STOP_RETRY_MAX = 2` in `engine.py`; no config key (repo config keys wait for Order 8).
- D5. Fast Stop (acceptance "within 10 s"): `check_test_before_stop()` decides from the trace first and computes
  `tree_hash()` only when the trace says tests are owed; the other-session scan reads only traces modified since the
  turn started.

Function ownership across the gate plans: this plan owns `_record_stop_denial`, `check_unresolved_denials`,
`check_test_before_stop`, a NEW Stop branch at the top of `record_tool_activity` (Order 2 owns its UserPromptSubmit
block), the other-session scan inside the Stop branch of `check_mutation_authorization` (~lines 1905-1912; Order 2
owns the forged-approval block above it, Order 6 the message tail below it), `HookEngine.evaluate`, and the Stop
branches of the adapters' `format_response`.

## Steps

### Step 1: Stop denials out of the tool-denial gate
**Files**: scripts/alongkit/hooks/predicates.py
- `check_unresolved_denials()`: filter `d.get("tool") != "Stop"` when building `held` (D1).
- `_record_stop_denial()`: `if gate == "unresolved_gate_denial": return` before any write (D2).

### Step 2: A passing Stop settles open Stop denials
**Files**: scripts/alongkit/hooks/predicates.py
- `record_tool_activity()`: new early branch for `event.event_type == HookEventType.STOP` (the engine calls it only
  for allowed events): for each open item of this session's `stop_denials` (both roots, as `stop_denials()` reads
  them) set `state: "resolved"`, `via: "stop-passed"`, `resolve_ts`; append `session.append_event(ctx, slug, key,
  "resolve", extra={"id": ..., "via": "stop-passed"})` when the blackboard exists; reset `stop_streak`. Reuse the
  loop shape of `approve_stop_denials()` (~lines 708-734) through a small shared helper rather than a third copy.

### Step 3: Engine bound on consecutive Stops
**Files**: scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/adapters/claude.py, scripts/alongkit/hooks/adapters/codex.py, scripts/alongkit/hooks/adapters/generic.py, scripts/alongkit/hooks/adapters/pi.py
- In `HookEngine.evaluate()`, where an enforcing gate's non-allow result is returned for a STOP event: read the
  session trace (`predicates.load_activity_trace`, key `predicates.event_session_key(event)`), bump `stop_streak`
  for the current `session.last_user_prompt_at()`; when `count >= STOP_RETRY_MAX` return
  `GateResult(decision=ALLOW, notice=..., gate_name=...)` after `record_audit_entry(..., "stop-bound")`. The denial
  is still recorded (Step 1 keeps it out of the unresolved gate).
- Adapters: on a STOP event with an allow result carrying `notice`, Claude and Codex emit the same
  `{"systemMessage": ...}` they emit today under `stop_hook_active` (dsh inherits Claude's: `DeepSeekHarnessAdapter`
  subclasses `ClaudeCodeAdapter`, `dsh.py` ~line 149); generic (and OpenCode, a `GenericCliAdapter` subclass) and pi
  (own `format_response`, `pi.py` ~line 225) return `(0, notice)`, which `along_hook.py` (~lines 507-511) writes to
  stdout.

### Step 4: Stop stays fast
**Files**: scripts/alongkit/hooks/predicates.py
- `check_test_before_stop()`: move the trace timestamp evaluation (~lines 2274-2294) before the `tree_hash()` call
  (~line 2270); return None when neither source nor doc edits are owed; compute `tree_hash()` and the green-run
  lookup only when the trace would deny (the green run can still excuse it). Behaviour is unchanged; only the order.
- `check_mutation_authorization()` Stop branch, other-session scan (~lines 1905-1912): skip trace files whose
  `os.path.getmtime` is older than the turn start epoch (a trace that recorded writes this turn was written this
  turn). No change when the turn start is unknown.

### Step 5: Tests
**Files**: tests/test_anti_silent_fallback.py, tests/test_autonomous_gate_profile.py
- `test_stop_denial_does_not_hold_next_stop` (REQ-1, REQ-2): bound session; Stop denied by `test_before_stop`
  (edit recorded, no test); record a lifecycle test run; Stop again -> allowed; ledger has a `resolve` with
  `via: "stop-passed"`; `check_unresolved_denials` returns None.
- `test_unresolved_gate_records_no_stop_denial`: open tool denial; Stop denied by `unresolved_gate_denial`; trace
  `stop_denials` holds no item with that gate.
- `test_two_consecutive_unmet_stops_terminate` (acceptance 1): generic runtime, unmet `test_before_stop`; Stop 1 ->
  exit 2; Stop 2 -> exit 0 with the "Not enforced again this turn" notice; a new UserPromptSubmit resets the bound.
- `test_stop_skips_tree_hash_when_nothing_owed` and `test_stop_fixture_under_ten_seconds` (acceptance 2): temp git
  repo with 300 stale activity traces; `mock.patch.object(testruns, "tree_hash")` asserts no call; a full engine
  Stop finishes in well under 10 s (assert < 10 s, report the measured time in the test output).
- Keep `test_bound_stop_denial_ack_lifecycle` (ledger `deny` with the id still written) and
  `test_stop_time_revocation_under_held_state_lock` (its explicit ack before the next Stop becomes unnecessary but
  stays valid).

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_anti_silent_fallback.py tests/test_autonomous_gate_profile.py tests/test_gate_friction.py tests/test_hooks_core.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hooks_claude.py tests/test_hooks_codex.py tests/test_hooks_generic.py tests/test_hooks_dsh.py tests/test_hooks_pi.py tests/test_opencode_runtime.py -q`
- Full suite before wrap.

## Requirement -> Step map

- REQ-1 -> Step 1 (D1, D2), Step 2 (D3), Step 5 tests 1-2.
- REQ-2 -> Step 1, Step 3 (D4), Step 5 tests 1 and 3.
- Acceptance "10 s" -> Step 4, Step 5 test 4.

## Risks & Edge Cases

- The bound lets an agent end a turn with tests still owed after one forced continuation. That is today's Claude and
  Codex behaviour; the denial stays visible (`along gates denials`, `stop_denials`) and `along wrap` still runs its
  own test checks.
- `require_plan_approval` Stop denials keep their `along gates ack <id>` path (the gate reads `stop_denials` state
  `acked`); Step 2 marks them `resolved` only when a Stop passes.
- OpenCode's JSON-RPC `-32603` on a Stop rejection (spike observation) is ACP transport behaviour owned by
  `bug--codex-acp-headless-gaps` / `bug--linux-container-acp-hook-gaps` (Orders 17-18); with Step 3 the second Stop
  no longer returns a rejection, which reduces but does not fix that path.
- mtime filter on Windows: NTFS mtime resolution is fine for minutes-long turns; on any `OSError` the trace is read.

## Operator decisions (2026-12-18)

- Q1: Stop rejections are excluded from `unresolved_gate_denial` for all runtimes (D1). Accepted.
- Q2: `STOP_RETRY_MAX = 2`. Accepted, with this rationale recorded: an unbounded Stop block is not achievable on
  Claude and Codex (`stop_hook_active`) and loops OpenCode / pi; the let-through Stop is recorded as an unresolved
  denial visible next turn, and the hard enforcement stays at `along wrap` and `along commit`.
