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
- `_plan_next_step(repo_root, slug, how, key) -> str` per D2, using `session.issue_plan_state()`,
  `session.plan_status()`, `session.issue_plan_file()` / `session.plan_path()` (for the path shown, made
  repo-relative with `repo.safe_relpath`), `session.get_session_phase()` and `session.EDIT_PHASES`. Pure: reads only.

### Step 2: Streak and message
**Files**: scripts/alongkit/hooks/predicates.py
- `_bump_plan_gate_streak(repo_root, key, slug, plan_state) -> int` (D1), saved with `save_activity_trace`.
- In the PreToolUse tail of `check_mutation_authorization()`: bump the streak; when `count >= PLAN_GATE_HINT_AFTER`
  build `reason = f"PLAN_REQUIRED [gate: require-plan-approval]: no approved plan for {target}. Next step: {step}
  (hold {count} for this plan state; every further edit is held the same way)."` and keep the target path; else the
  current text. The ASK / DENY / autonomous routing below it is unchanged.
- Stop tail: replace the generic `approve` route text with `_plan_next_step(...)` (D3); id, ack and revert advice
  unchanged.

### Step 3: Tests
**Files**: tests/test_inquiry_gate.py
- `test_third_hold_names_next_step_draft` (acceptance 2): bound issue with no plan; three `edit_file` PreToolUse
  holds; 1st and 2nd keep the current text; the 3rd contains `along plan draft <slug>`.
- `test_hint_follows_plan_state`: plan drafted (`needs-approval`) -> the 3rd hold says the plan waits for the user's
  yes and names `along plan approve <slug>`, not `plan draft`; changing the state restarts the count.
- `test_read_only_calls_free_end_to_end` (acceptance 1, REQ-2): through `HookEngine` with the Claude adapter and a
  bound issue without an approved plan, raw `Read`, `Grep`, `Glob` and `Bash` with `along plan status`,
  `along issue find x`, `git log -n 3` -> all allowed, no `require_plan_approval` audit entry, streak unchanged.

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

## Open questions for the operator

- Q1 (from the ticket): include the plan-supersede checkbox handling for `along wrap`? Default: no, file it as a
  separate ticket (D4).
- Q2: threshold 3 as the ticket says? Default: yes, constant `PLAN_GATE_HINT_AFTER = 3`.
