# Plan: ack vs approve - one meaning each, named everywhere

## Execution Mode
Role-Based

Few code lines, but more than three files (gates CLI, session, gate catalogue, protocol
sources, docs); routed to `along-team` per AGENTS.md. Steps 1-3 are code, 4-5 are text.

## Facts verified in code
- `session.denial_status` (`session.py:1602`): an `ack` is `verified` only when
  `last_user_prompt_at(ack_session) > ack_ts`. A decision the user gave before `ack` never counts.
- `along gates approve` (`commands/gates.py`, `_handle_denials`): writes `resolve` via
  `user-approval` for the chosen denials. It checks nothing: no user message is required.
  So today `approve` is the weaker command, `ack` the stricter one, which is the opposite of
  what their names suggest.
- `approve` is absent from: `along gates --help` (`gates.py:131-142`), `session.denial_blockers`
  message, the Stop gate messages (`default_gates.yaml` `unresolved_gate_denial.error`,
  `predicates.check_unresolved_denials`), `.along/PROTOCOL.md` checklist item 4,
  the AGENTS.md gate line, `docs/topic--cli-reference.md`, ADR-2026-10-23 (it predates `approve`,
  added under `bug--engine-atomicity-and-gate-resilience`). Only the wrap error names it.
- Protocol text sources: `skills/along-init/protocol.md` (AGENTS.md managed block) and
  `skills/along-init/protocol-reference.md` (`.along/PROTOCOL.md`); the repo copies are
  refreshed from them by `along init` / `along update`, never hand-edited.

## Meaning after the change
- `ack <id> --note`: "I told the user what was not done". Settles once the user has replied
  after the denial **and** the ack is recorded (order of reply and ack no longer matters,
  as long as the reply is after the denial).
- `approve <id> --reason`: "the user decided to accept the denial". Settles now, but only
  when the user sent a message after the denial (same rule as `along plan approve`;
  unverified when the runtime records no user messages).

## Steps

### Step 1: ack verification (`session.py`, `denial_status`)
Compare the user's last prompt with the **denial** `ts` instead of the ack `ts`:
`verified = prompt_at > denial_ts`, where the prompt is the last one of the ack's session.
A reply before the denial still does not count.

### Step 2: approve guard (`gates.py`, `approve` branch)
For each chosen denial (non-Stop and Stop alike): require
`session.last_user_prompt_at(repo_root, key) > d["ts"]`; when the runtime has no record
(None), allow and mark `via: user-approval-unverified`. Otherwise exit 2:
`denial <id> was raised after the user's last message; tell the user, wait for their reply,
then approve (or use 'along gates ack' to record that you told them)`.
**Decision for the user**: this tightens `approve`; drop Step 2 if `approve` should stay an
unchecked override.

### Step 3: messages and help
- `gates.py` help: add `along gates approve (ID... | --all) [--reason "..."] [--issue SLUG]`
  and one line each for `ack` and `approve` with the meanings above.
- `session.denial_blockers`, `default_gates.yaml` `unresolved_gate_denial.error`,
  `predicates.check_unresolved_denials`: end with
  `... then 'along gates ack <id> --note "..."' (you told the user) or
  'along gates approve <id>' (the user already accepted it)`.
- `lifecycle.py` wrap error: same two-command wording.

### Step 4: protocol and docs (text only)
- `skills/along-init/protocol-reference.md` item 4 and `skills/along-init/protocol.md` gate
  line: name both commands. Then `along update` (or `along init`) to refresh the repo's
  `AGENTS.md` / `.along/PROTOCOL.md`; check the diff.
- `docs/topic--cli-reference.md`: add an `along gates approve` entry next to `ack`.
- `docs/topic--runtime-hooks-and-gates.md` "Gate denials": one sentence on `approve`.
- No ADR edit (ADRs are never edited); record a new ADR superseding the settlement part of
  ADR-2026-10-23 via `/along-decision-sync` at wrap.

### Step 5: tests (`tests/test_anti_silent_fallback.py`)
- help output contains `approve`;
- denial -> user prompt -> `ack` -> wrap not blocked (new order);
- denial -> `ack` -> no prompt -> still "awaiting the user's reply" (unchanged);
- user prompt before the denial, then `ack` -> still waiting;
- `approve` with no prompt after the denial -> exit 2; with one -> settled;
- the Stop gate and closeout messages name both commands.

### Step 6: verify
`python .along/scripts/test.py`.

## Out of scope
- Denial lifetime and auto-settling: `feat--gate-denial-lifecycle`.
