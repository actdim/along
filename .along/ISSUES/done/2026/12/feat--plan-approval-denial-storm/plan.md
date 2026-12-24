# Plan: require_plan_approval names the concrete next step after repeated holds; read-only calls stay free

Execution Mode: Direct
Order: 6
Depends on: bug--gate-approval-baseline-false-positive (Order 2), bug--stop-hook-denial-loop (Order 5): all three edit `check_mutation_authorization` in `predicates.py` (different blocks); land in order and rebase
Touches: scripts/alongkit/hooks/predicates.py, tests/test_inquiry_gate.py

## Problem & Root Cause (verified in code and in the audit log)

Measured on 2026-12-17 (cheap: `along gates stats` and one pass over the 1.1 MB
`.along/diagnostics/hooks_audit.jsonl`, 1829 lines):
- `along gates stats` reports 979 `require_plan_approval` blocks (the ticket's 1637 is not reproducible in this
  repository; it may count another root). About 827 of the 979 carry reasons that no longer exist in the code:
  "Inquiry Read-Only Invariance", "Unclassified Tool Nature", "Destructive Action" (Sep-Oct 2026, mostly
  `run_command`). They came from the tool-nature classifier removed by commit `348766f8` (2026-10-17,
  `debt--gate-simplification`). All "Repeated blocks" rows of `along gates stats` are of these legacy kinds.
- `along gates stats --since 2026-10-18`: 152 blocks, no repeated-identical loops. Of those, 97 come from one Claude
  conversation on 2026-12-14 (18:17-18:40), all `edit_file` with decision `ask` on different source files of one
  issue without an approved plan; 36 are Stop denials under conversation id `ses-1`, which is a test fixture key
  leaking into the real audit log (owned by `bug--test-runs-pollute-global-diagnostics`, Order 9).

So the ticket is partly stale:
- REQ-2 (read-only tools are not held) is already true since `348766f8`: at PreToolUse
  `check_mutation_authorization()` (~lines 1788-1823) returns None for every tool outside `WRITE_TOOLS`, and for shell
  tools unless they carry explicit `TargetFiles` (an embedded patch). Read, Grep, Glob, list and all shell commands
  (including read-only `along` commands) are never held. `tests/test_inquiry_gate.py`
  (`test_safe_read_tools_allowed_in_inquiry_phase`, `test_safe_read_commands_allowed_in_inquiry_phase`) cover the
  predicate directly; there is no end-to-end test through an adapter and the engine.
- REQ-1 is open: the hold message (~lines 1942-1972) is the same on the 1st and the 50th hold. It lists every route
  ("EnterPlanMode / ExitPlanMode, or write the plan ..., or along plan approve") whatever the plan's state is, so an
  agent whose plan already waits for the user's yes is told to draft one again.

## Design / Decisions

- D1. Streak: the predicate counts its own PreToolUse holds per agent session and issue in the activity trace,
  `trace["plan_gate_streak"] = {"slug", "plan_state", "count"}`; the count restarts when the slug or the plan state
  (`session.issue_plan_state`) changes, e.g. after `along plan draft` or an approval. ASK and DENY both count (the
  December storm was 97 asks). No time window and no turn key, so this plan does not touch the UserPromptSubmit
  block owned by Order 2.
- D2. From the 3rd hold on (REQ-1, `PLAN_GATE_HINT_AFTER = 3`), the message leads with one next step chosen from the
  plan state, then the count:
  - no plan or scaffold plan: `along plan draft <slug>`, write `.along/ISSUES/<key>/plan.md`, show the path, stop
    editing until the user answers;
  - `needs-approval`: the plan at `<path>` waits for the user's yes; stop editing and ask; after the yes
    `along plan approve <slug>`;
  - `needs-rework`: revise the plan with the user (`along plan revise <slug> --plan-file ... --reason ...`);
  - `approved` but not confirmed on this machine (`PLAN_UNCONFIRMED`): `along plan approve <slug>` after the user
    confirms;
  - approved and ready but the session phase is not an edit phase: `along start <slug>` re-binds with the approval;
  - unbound session under `enforce_unbound`: `along start <slug>` first.
  Holds 1-2 keep today's text, so the common first-contact message and the tests that match it do not change.
- D3. The Stop message (~lines 1959-1962) uses the same next-step text (no streak: a Stop is one per turn).
- D4. Out of scope, proposed as separate tickets (not created by this plan): wrap friction when a plan revision
  supersedes earlier `- [ ]` checkboxes (ticket Open Question), and the `destructive_command` false alarms on
  PowerShell `$var` cleanup in temp dirs (`d-4011b5`, `d-f3fb74`).

Function ownership: this plan adds `_plan_next_step()` and `_bump_plan_gate_streak()` and changes only the message
tail of `check_mutation_authorization()` (from `target = ...` ~line 1942 to the end). Order 2 owns the
forged-approval block, Order 5 the other-session scan in the Stop branch.

## Steps

### Step 1: Next-step helper
**Files**: scripts/alongkit/hooks/predicates.py
- Module constant `PLAN_GATE_HINT_AFTER = 3` next to the other gate constants at the top of `predicates.py`.
- New function, placed directly above `check_mutation_authorization()` (line 1772):
  `_plan_next_step(repo_root: str, slug: Optional[str], key: Optional[str]) -> str`. Pure: reads only. Uses
  `session.issue_plan_state()` (`session.py` line 1678), `session.issue_plan_file()` (line 1503) falling back to
  `session.plan_path()` (line 1508) for `<path>` (made repo-relative with `repo.safe_relpath(path, repo_root)`,
  `repo.py` line 475, POSIX slashes), `session.get_session_phase()` (line 919) and `session.EDIT_PHASES` (line 36).
  Returns exactly one of (D2), checked in this order:
  1. `slug` is None: `"run 'along start <slug>' to bind this session to its issue first"`.
  2. state None (no plan or scaffold plan): `f"run 'along plan draft {slug}', write the plan into {path}, show that
     path to the user, and stop editing until the user answers"`.
  3. state `needs-approval`: `f"the plan at {path} waits for the user's yes; stop editing and ask the user; after
     the yes run 'along plan approve {slug}'"`.
  4. state `needs-rework`: `f"revise the plan with the user: 'along plan revise {slug} --plan-file <file> --reason
     \"...\"'"`.
  5. state `session.PLAN_UNCONFIRMED`: `f"the plan of {slug} is approved but not confirmed on this machine; run
     'along plan approve {slug}' after the user confirms"`.
  6. state `session.PLAN_READY` and phase not in `session.EDIT_PHASES`: `f"run 'along start {slug}' to re-bind with
     the approval"`.
  7. anything else: the current generic `approve` text (lines 1945-1948).

### Step 2: Streak and message
**Files**: scripts/alongkit/hooks/predicates.py
- New function above `check_mutation_authorization()`:
  `_bump_plan_gate_streak(repo_root: str, key: Optional[str], slug: Optional[str], plan_state: Optional[str]) -> int`
  (D1): `trace = load_activity_trace(repo_root, key)`; `s = trace.get("plan_gate_streak")`; when `s` is a dict with
  the same `slug` and `plan_state`, `count = s["count"] + 1`, else `count = 1`; `trace["plan_gate_streak"] =
  {"slug": slug, "plan_state": plan_state, "count": count}`; `save_activity_trace(repo_root, trace, key)`; return
  `count`.
- PreToolUse tail of `check_mutation_authorization()` (the `reason = (...)` at line 1963): before it,
  `count = _bump_plan_gate_streak(repo_root, key, slug, session.issue_plan_state(repo_root, slug) if slug else None)`.
  When `count >= PLAN_GATE_HINT_AFTER`: `reason = f"PLAN_REQUIRED [gate: require-plan-approval]: no approved plan
  for {target} to edit '{changed[0]}'. Next step: {_plan_next_step(repo_root, slug, key)} (hold {count} for this
  plan state; every further edit is held the same way)."`; else the current text unchanged. The ASK / DENY /
  autonomous routing below it (lines 1965-1972) is unchanged.
- Stop tail (lines 1949-1962): in the returned message replace `approve ({approve})` with
  `approve ({_plan_next_step(repo_root, slug, key)})`; id, ack and revert advice unchanged; no streak bump on Stop
  (D3).

### Step 3: Tests
**Files**: tests/test_inquiry_gate.py (new class `TestPlanGateNextStep`, after `TestHookEngineInquiryIntegration`,
line 197; fixture as that class's `setUp`: `tempfile.mkdtemp(prefix="along-engine-inquiry-")`, `.along/ISSUES` and
`.along/.session` created, `write_gates_opt_in(self.temp_dir)`; issue `feat--<slug>.md` with `status: in-progress`,
`session.init_session(...)`, `session.bind_session(self.temp_dir, slug, key=key)` with
`key = session.session_key("claude", "sess-plan")` and `mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": key})`;
`tearDown` removes the temp dir)
- `test_third_hold_names_next_step_draft` (acceptance 2): no plan file; call `check_mutation_authorization` three
  times with a PreToolUse `edit_file` event targeting `src/a.py` (runtime `claude`, `conversation_id="sess-plan"`);
  `str()` of holds 1 and 2 does not contain `Next step:`; hold 3 contains `Next step:` and
  `along plan draft <slug>` and `hold 3`.
- `test_hint_follows_plan_state`: write a non-scaffold plan with `session.write_issue_plan(root, slug, text,
  "test")` (`session.py` line 1580) and `session.set_plan_status(root, slug, "needs-approval")` (line 1603); three
  holds -> hold 3 names `along plan approve <slug>` and not `along plan draft`; then set
  `needs-rework` and hold once more -> no `Next step:` (count restarted at 1).
- `test_read_only_calls_free_end_to_end` (acceptance 1, REQ-2): `HookEngine(config=HooksConfig(),
  repo_root=self.temp_dir)`; events parsed by `ClaudeCodeAdapter().parse(json.dumps(<payload>), HookEventType.PRE_TOOL_USE)`
  (`claude.py` line 74; payload keys `tool_name`, `tool_input`, `session_id="sess-plan"`, `cwd=<temp>`) for raw `Read`, `Grep`,
  `Glob` and `Bash` with commands `along plan status`, `along issue find x`, `git log -n 3`; every result
  `is_allowed`; the audit log `<temp>/.along/diagnostics/hooks_audit.jsonl` is absent or has no line containing
  `require_plan_approval`; `load_activity_trace(...)` has no `plan_gate_streak`.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inquiry_gate.py tests/test_anti_silent_fallback.py tests/test_autonomous_gate_profile.py tests/test_gate_friction.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hooks_claude.py tests/test_hooks_core.py -q`
- Full suite before wrap.

## Requirement -> Step map

- REQ-1 -> Steps 1-2 (D1, D2), Step 3 tests 1-2.
- REQ-2 -> already met by `348766f8` (verified above); locked end to end by Step 3 test 3.

## Risks & Edge Cases

- Messages matched by tests: only holds 3+ change, and the prefix `PLAN_REQUIRED [gate: require-plan-approval]` is
  kept (stats and docs key on it).
- Writing the trace in a PreToolUse predicate adds one small JSON write per hold; the Stop branch already writes the
  same file.
- `along gates stats` keeps counting legacy entries; `--since` already exists to read current behaviour, so no change
  there.

## Commands (in order)

```bash
# 1. After Steps 1-3: green
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inquiry_gate.py -q
# 2. Neighbouring gate tests: green (holds 1-2 keep today's text)
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inquiry_gate.py tests/test_anti_silent_fallback.py tests/test_autonomous_gate_profile.py tests/test_gate_friction.py -q
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hooks_claude.py tests/test_hooks_core.py -q
# 3. Lint and typography: no findings
along lint scripts/alongkit/hooks/predicates.py tests/test_inquiry_gate.py
along sanitize
# 4. Full suite before wrap: green
python .along/scripts/test.py -q
```

## Definition of done

- [x] `test_read_only_calls_free_end_to_end` green (acceptance 1: read-only calls are allowed without an approved
      plan).
- [x] `test_third_hold_names_next_step_draft` and `test_hint_follows_plan_state` green (acceptance 2: repeated
      denial carries the next-step hint).
- [x] Commands 2-4 green; existing tests matching the first-contact message unchanged; `along lint` and
      `along sanitize` clean (acceptance 3).

## Decisions taken

- Plan-supersede checkbox handling for `along wrap` is out of scope; file it as a separate ticket (D4)
  (default, operator may override).
- Threshold 3 as the ticket says: `PLAN_GATE_HINT_AFTER = 3` (default, operator may override).
- The `destructive_command` PowerShell `$var` false alarms (`d-4011b5`, `d-f3fb74`) are out of scope; separate
  ticket (default, operator may override).

## Do not

- Do not touch the forged-approval block of the Stop branch (Order 2) or the other-session scan in the Stop branch
  (Order 5), `record_tool_activity`, `_record_stop_denial` or `check_unresolved_denials` (Order 5).
- Do not change the prefix `PLAN_REQUIRED [gate: require-plan-approval]` or the text of holds 1-2.
- Do not change which tools the gate holds (REQ-2 is already met; this plan only locks it with a test).
- Do not change `along gates stats` or clean the legacy audit entries.
- Do not edit existing tests to make them pass; only add the tests named in Step 3.
- Do not use the real `~/.along` or this repository's `.along/` in tests.
