# Plan: Stop denials stop feeding unresolved_gate_denial, consecutive Stops are bounded, Stop stays fast

Execution Mode: Role-Based
Order: 5
Depends on: bug--gate-approval-baseline-false-positive (Order 2: same module, `record_tool_activity` and the Stop branch of `check_mutation_authorization`; land 2 first, then rebase)
Touches: scripts/alongkit/hooks/predicates.py, scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/models.py, scripts/alongkit/hooks/adapters/claude.py, scripts/alongkit/hooks/adapters/codex.py, scripts/alongkit/hooks/adapters/generic.py, scripts/alongkit/hooks/adapters/pi.py, tests/test_anti_silent_fallback.py, tests/test_autonomous_gate_profile.py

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
  consecutive denied Stops per session and turn (`trace["stop_streak"] = {"turn": turn_start, "count": n}`); at
  most `STOP_RETRY_MAX = 2` denied Stops per turn are returned as denials; the 3rd consecutive denied Stop of a turn
  is returned as ALLOW with `notice = "[Along] Not enforced again this turn: <reason>"` and an audit entry with mode
  `stop-bound` (operator decision 2026-12-18). Claude's and Codex's own `stop_hook_active` handling in the adapters
  (allow on the Stop that follows a forced continuation) stays as it is: it ends the turn earlier, which is within
  the bound. The streak resets on a new user message (different `turn`) or a passing Stop. Constant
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
- `check_unresolved_denials()` (line 2209): the `held` comprehension (~line 2227) gets the extra condition
  `d.get("tool") != "Stop"` (D1). `session.denial_status()` (`session.py` line 1319) already copies `tool` from the
  ledger event (~line 1335), so no ledger change is needed.
- `_record_stop_denial()` (line 533): first statement `if gate == "unresolved_gate_denial": return` (D2).

### Step 2: A passing Stop settles open Stop denials
**Files**: scripts/alongkit/hooks/predicates.py
- New helper `_settle_stop_denials(repo_root: str, key: Optional[str], ids: Optional[List[str]], via: str,
  note: str = "") -> List[Dict[str, Any]]`, extracted from the body of `approve_stop_denials()` (lines 708-734):
  same roots (`repo_root` plus `session.binding_root(repo_root)` when different), same match rule
  (`d.get("state") != "resolved"`, and `d.get("id") in ids` unless `ids is None`, which means every unresolved
  item), same writes (`state = "resolved"`, `via`, `note` only when non-empty, `resolve_ts`), same ledger append
  (`session.append_event(ctx, slug, key, "resolve", extra={"id": ..., "via": via, "note": note})` only when
  `session.load_state(ctx, slug)`, omit `note` from `extra` when empty). `approve_stop_denials()` becomes
  `return _settle_stop_denials(repo_root, key, ids, "user-approval", reason or "User approved")`; its observable
  behavior does not change.
- `record_tool_activity()` (line 761): new branch BEFORE the existing `USER_PROMPT_SUBMIT` block (line 773; that
  block belongs to Order 2): `if event.event_type == HookEventType.STOP:` -> `key = event_session_key(event)`;
  `_settle_stop_denials(repo_root, key, None, "stop-passed")`; then load the trace, `trace.pop("stop_streak",
  None)`, save; `return None`. The engine calls `record_tool_activity` only for events every gate allowed (engine.py
  line 157-159), so this runs only for passing Stops.

### Step 3: Engine bound on consecutive Stops
**Files**: scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/models.py, scripts/alongkit/hooks/adapters/claude.py, scripts/alongkit/hooks/adapters/codex.py, scripts/alongkit/hooks/adapters/generic.py, scripts/alongkit/hooks/adapters/pi.py
- `engine.py`: module constant `STOP_RETRY_MAX = 2`; new method
  `HookEngine._stop_bound(self, event: HookEvent, root: Optional[str], result: GateResult) -> Optional[GateResult]`:
  returns None unless `event.event_type == HookEventType.STOP` and `root`. Otherwise:
  `key = predicates.event_session_key(event)`; `turn = session.last_user_prompt_at(root, key) or ""`;
  `trace = predicates.load_activity_trace(root, key)` (load AFTER `record_gate_denial`, which saves the same trace
  in `_record_stop_denial`; loading earlier would overwrite `stop_denials`); `streak = trace.get("stop_streak")`;
  `count = streak["count"] + 1 if isinstance(streak, dict) and streak.get("turn") == turn else 1`; save
  `trace["stop_streak"] = {"turn": turn, "count": count}` with `predicates.save_activity_trace`. When
  `count > STOP_RETRY_MAX`: `allowed = GateResult(decision=GateDecision.ALLOW, exit_code=0, gate_name=result.gate_name,
  reason=result.reason, notice=f"[Along] Not enforced again this turn: {result.reason}")`;
  `record_audit_entry(root, event, allowed, "stop-bound")`; return `allowed`. Else return None.
- In `HookEngine.evaluate()` (line 57), inside `if self.config.is_enforcing(gate.name):` (line 116), right after the
  `record_gate_denial(...)` call (lines 117-118): `bounded = self._stop_bound(event, effective_root, result)`;
  `if bounded: return bounded`. ASK routing below it is unchanged (Stop gates return DENY).
- Adapters, Stop with an ALLOW result carrying `notice`:
  - `claude.py` `format_response` (line 170): before the final `return 0, ""`, add
    `if result.notice and self._event_type == HookEventType.STOP: return 0, json.dumps({"systemMessage": result.notice})`.
    dsh inherits it (`DeepSeekHarnessAdapter` subclasses `ClaudeCodeAdapter`, `dsh.py` ~line 149).
  - `codex.py` `format_response` (line 307): same branch, same JSON.
  - `generic.py` `format_response` (line 330, also used by OpenCode via `GenericCliAdapter` subclassing) and `pi.py`
    `format_response` (line 225) do not store the event type (verified: `effective_event_type` is local to
    `parse_event`). Add `STOP_BOUND_PREFIX = "[Along] Not enforced again this turn"` to
    `scripts/alongkit/hooks/models.py` (both `engine.py` and the adapters already import from `..models` / `.models`;
    importing `engine` from an adapter would be circular because `engine.py` imports `.adapters`). `_stop_bound`
    builds the notice as `f"{STOP_BOUND_PREFIX}: {result.reason}"`. In both adapters, before the final
    `return 0, ""`: `if result.notice and result.notice.startswith(STOP_BOUND_PREFIX): return 0, result.notice`.
    `along_hook.py` (~lines 507-511) writes an exit-0 response to stdout.
  - `engine.py` imports to add: `from .. import session`; extend the predicates import (line 23) with
    `event_session_key, load_activity_trace, save_activity_trace`; `STOP_BOUND_PREFIX` from `.models`.
  - The existing `stop_hook_active` branches (`claude.py` line 188, `codex.py` line 327) are unchanged.

### Step 4: Stop stays fast
**Files**: scripts/alongkit/hooks/predicates.py
- `check_test_before_stop()` (line 2240): move the trace block (`trace = load_activity_trace(...)` through the
  computation of `has_source_edits` / `has_doc_edits`, ~lines 2274-2294) above the `tree = testruns.tree_hash(...)`
  line (line 2270); then `if not has_source_edits and not has_doc_edits: return None`; then the existing
  `tree_hash()` + `green_run_for()` excuse; then the existing deny messages. Behaviour is unchanged; only the order.
- `check_mutation_authorization()` Stop branch, other-session scan (lines 1906-1912, the `for fname in
  os.listdir(act_dir)` loop): compute `turn_epoch` once from `session.last_user_prompt_at(repo_root, trace_key)`
  (ISO string -> `datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()`; None when missing or unparsable);
  skip a file when `turn_epoch is not None and os.path.getmtime(path) < turn_epoch`; on `OSError` read it as today.
  No other change in this branch (Order 2 owns the forged-approval block above, Order 6 the message tail below).

### Step 5: Tests
**Files**: tests/test_anti_silent_fallback.py, tests/test_autonomous_gate_profile.py
Fixture: `_BoundSession` in `tests/test_anti_silent_fallback.py` (line 94: temp root `tempfile.mkdtemp(prefix=
"along-denials-")`, bound key `session.session_key("claude", "sess-1")`, `ALONG_SESSION_KEY` patched, user prompt
recorded at `PAST`); helpers `_engine(*gates)`, `_stop()`. Add a test gate class next to `_DenyTarget` (line 69):
`_DenyStop(BaseGate)` with `name = "test_before_stop"` that returns `GateResult(decision=DENY, reason="tests owed",
gate_name=self.name, exit_code=2)` for STOP events while `self.owed` is True, ALLOW otherwise. New class
`TestStopLoop(_BoundSession)`:
- `test_stop_denial_does_not_hold_next_stop` (REQ-1, REQ-2): engine with `_DenyStop()` and the real
  `unresolved_gate_denial` declarative gate (as `TestStopGate`, line 260, builds it); Stop 1 denied; set
  `gate.owed = False`; Stop 2 -> `is_allowed`; ledger (`session.load_events(self.root, SLUG)`) holds a `resolve`
  with `via == "stop-passed"` for Stop 1's id; `check_unresolved_denials(self._stop(), self.root)` is None.
- `test_unresolved_gate_records_no_stop_denial` (D2): `self._deny_push()` (open tool denial); Stop denied by
  `unresolved_gate_denial`; `predicates.stop_denials(self.root, self.key)` holds no item with
  `gate == "unresolved_gate_denial"`.
- `test_consecutive_unmet_stops_terminate` (acceptance 1): engine with `_DenyStop()` (owed stays True); Stop 1 and
  Stop 2 -> DENY, `GenericCliAdapter().format_response(result)[0] == 2`; Stop 3 -> ALLOW with `notice` starting
  `"[Along] Not enforced again this turn: tests owed"`, generic adapter returns `(0, notice)`; audit log has a
  `stop-bound` entry; then `session.record_user_prompt(self.root, self.key)` (new turn) and Stop 4 -> DENY again.
- `test_claude_adapter_reports_bound_notice`: the Stop 3 result through `ClaudeCodeAdapter.format_response` returns
  exit 0 and JSON `{"systemMessage": <notice>}`.
- `test_stop_skips_tree_hash_when_nothing_owed` (acceptance 2): `git init` the temp root (as
  `test_bound_stop_denial_ack_lifecycle`, line 433, does), no edits in the trace; `mock.patch.object(testruns,
  "tree_hash")`; `check_test_before_stop(self._stop(), self.root)` is None and the mock was not called.
- `test_stop_fixture_under_ten_seconds` (acceptance 2): same repo plus 300 activity trace files under
  `<root>/.along/diagnostics/activity/` with mtime set 1 day back (`os.utime`); one full engine Stop with the
  default gates (`HookEngine(config=HooksConfig(), repo_root=self.root)`) measured with `time.monotonic()`; assert
  `elapsed < 10.0` and print the measured time.
- Keep `test_bound_stop_denial_ack_lifecycle` (line 433; ledger `deny` with the id still written) and
  `test_stop_time_revocation_under_held_state_lock` (`tests/test_autonomous_gate_profile.py` line 807; its explicit
  ack before the next Stop becomes unnecessary but stays valid) unchanged and green.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_anti_silent_fallback.py tests/test_autonomous_gate_profile.py tests/test_gate_friction.py tests/test_hooks_core.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hooks_claude.py tests/test_hooks_codex.py tests/test_hooks_generic.py tests/test_hooks_dsh.py tests/test_hooks_pi.py tests/test_opencode_runtime.py -q`
- Full suite before wrap.

## Requirement -> Step map

- REQ-1 -> Step 1 (D1, D2), Step 2 (D3), Step 5 `test_stop_denial_does_not_hold_next_stop`,
  `test_unresolved_gate_records_no_stop_denial`.
- REQ-2 -> Step 1, Step 3 (D4), Step 5 `test_stop_denial_does_not_hold_next_stop`,
  `test_consecutive_unmet_stops_terminate`.
- Acceptance "10 s" -> Step 4, Step 5 `test_stop_skips_tree_hash_when_nothing_owed`,
  `test_stop_fixture_under_ten_seconds`.

## Commands (in order)

```bash
# 1. After Steps 1-2: green
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_anti_silent_fallback.py tests/test_autonomous_gate_profile.py -q
# 2. After Steps 3-5: green
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_anti_silent_fallback.py tests/test_autonomous_gate_profile.py tests/test_gate_friction.py tests/test_hooks_core.py -q
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hooks_claude.py tests/test_hooks_codex.py tests/test_hooks_generic.py tests/test_hooks_dsh.py tests/test_hooks_pi.py tests/test_opencode_runtime.py -q
# 3. Lint and typography: no findings
along lint scripts/alongkit/hooks/predicates.py scripts/alongkit/hooks/engine.py scripts/alongkit/hooks/models.py scripts/alongkit/hooks/adapters/claude.py scripts/alongkit/hooks/adapters/codex.py scripts/alongkit/hooks/adapters/generic.py scripts/alongkit/hooks/adapters/pi.py tests/test_anti_silent_fallback.py
along sanitize
# 4. Full suite before wrap: green
python .along/scripts/test.py -q
```

## Definition of done

- [x] `test_consecutive_unmet_stops_terminate` green: Stops 1-2 denied, Stop 3 allowed with the
      "Not enforced again this turn" notice, a new user message re-arms the bound (acceptance 1).
- [x] `test_stop_fixture_under_ten_seconds` and `test_stop_skips_tree_hash_when_nothing_owed` green (acceptance 2).
- [x] `test_stop_denial_does_not_hold_next_stop` and `test_unresolved_gate_records_no_stop_denial` green (REQ-1,
      REQ-2).
- [x] Commands 2-4 green, including the unchanged `test_bound_stop_denial_ack_lifecycle` and
      `test_stop_time_revocation_under_held_state_lock`; `along lint` and `along sanitize` clean (acceptance 3).

## Risks & Edge Cases

- The bound lets an agent end a turn with tests still owed after two forced continuations (Claude and Codex end it
  after one through `stop_hook_active`, as today); the denial stays visible (`along gates denials`,
  `stop_denials`) and `along wrap` still runs its own test checks.
- `require_plan_approval` Stop denials keep their `along gates ack <id>` path (the gate reads `stop_denials` state
  `acked`); Step 2 marks them `resolved` only when a Stop passes.
- OpenCode's JSON-RPC `-32603` on a Stop rejection (spike observation) is ACP transport behaviour owned by
  `bug--codex-acp-headless-gaps` / `bug--linux-container-acp-hook-gaps` (Orders 17-18); with Step 3 the third Stop
  no longer returns a rejection, which reduces but does not fix that path.
- mtime filter on Windows: NTFS mtime resolution is fine for minutes-long turns; on any `OSError` the trace is read.

## Decisions taken

- Stop rejections are excluded from `unresolved_gate_denial` for all runtimes (D1) (operator decision 2026-12-18).
- `STOP_RETRY_MAX = 2`: at most 2 denied Stops in a row per turn; the 3rd Stop passes with the notice
  "[Along] Not enforced again this turn: <reason>" (operator decision 2026-12-18). Rationale: an unbounded Stop
  block is not achievable on Claude and Codex (`stop_hook_active`) and loops OpenCode / pi; the let-through Stop
  stays recorded in `stop_denials` and visible in `along gates denials`; hard enforcement stays at `along wrap` and
  `along commit`.
- The bound is a constant, not a config key (repo config keys wait for Order 8) (default, operator may override).
- Claude's and Codex's adapter-level `stop_hook_active` branches stay; they end the turn after one forced
  continuation, which is within the bound (default, operator may override).

## Do not

- Do not touch the UserPromptSubmit block of `record_tool_activity` or the forged-approval block of the Stop branch
  of `check_mutation_authorization` (Order 2), or the message tail of `check_mutation_authorization` from
  `target = ...` (line 1942) on (Order 6).
- Do not remove the ledger `deny` event for Stop denials (history and `test_bound_stop_denial_ack_lifecycle` rely on
  it); only `check_unresolved_denials` ignores it.
- Do not add a config key or read `.along/config.json` (Order 8).
- Do not change `testruns.tree_hash()` itself.
- Do not edit existing tests to make them pass; only add the tests named in Step 5.
- Do not use the real `~/.along` or this repository's `.along/` in tests.
