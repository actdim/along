# Plan: gate denials get an owner session, settle when the target is gone, show at start

## Execution Mode
Role-Based

Crosses the hook recorder (`hooks/predicates.py`), the ledger model (`session.py`), the
`start` and `gates` CLIs, the Stop attribution check and docs; routed to `along-team` per
AGENTS.md.

Order: land after `bug--gates-ack-approve-confusion` (both touch `denial_status` and the
denial messages); rebase the message strings on its wording.

## Decisions taken with the user (2026-12-23)
- Denials of ended sessions **keep blocking** closeout: no lifetime, no exemption. They are
  marked inherited and shown at `along start`, so the question reaches the user at the start
  of work. Target-gone settlement removes the stale ones.
- The Stop hook attributing another session's edits to this one is fixed here (REQ-5).

## Facts verified in code
- Deny events: `predicates._record_denial_event` -> `session.record_event(repo_root, key, "deny", extra)`;
  the event carries `session` (the recording session key), `ts`, `target` (redacted
  `audit_target`: a command line or a file path, cut to 200 chars), `tool`, `gate`,
  `procedural`. No raw path, no "did the file exist" flag.
- Trace: `trace["open_denials"]` entries `{id, gate, digest, ts, ctx, slug}` per session.
- Settling today: retry on the same digest (`_resolve_retried_denials`), `approve` event for
  procedural gates, `settle_projection_denials` for `projection_protection`,
  `gates approve` / `gates ack`, Stop denials `stop-passed`. Nothing looks at whether the
  target still exists or whether the recording session is still alive.
- `session.denial_status(ctx, slug)` reads all `deny` events of the issue from any session;
  `denial_blockers` turns every open one into a wrap / `issue done` / closeout blocker
  (unchanged by this plan).
- Bindings: `session.load_binding(root, key)` (`bindings_dir`, one JSON per session key, field
  `slug`); removed by wrap (`unbind_slug`), replaced on rebind, garbage-collected by
  `gc_bindings` after `BINDING_MAX_AGE_HOURS`.
- `commands/lifecycle.py` `handle_start_command`: prints "-> Marked issue in-progress" and
  binding info; no denial output.
- `gates denials` prints id, ts, gate, state, target, note; no session.
- Stop attribution (`predicates.py`): on `UserPromptSubmit` a session sets
  `trace["turn_baseline"]` and resets `trace["turn_writes"] = []` (line ~827). At Stop
  (line ~2110-2150) a change since this session's baseline is excused only when another
  session's **current** `turn_writes` holds it, and only other traces modified after this
  turn started are read. If the other session wrote the file and then began a new turn, its
  `turn_writes` no longer lists the file, and the change is attributed to this session.
  Observed 2026-12-23 with `scripts/along_kb_sync.py` / `scripts/alongkit/provenance.py`
  (commit `4ecb82f0` by another session during this session's read-only turn). This is the
  likely cause, not yet reproduced: Step 5 starts with a failing test.

## Steps

### Step 1: record path facts (`predicates._record_denial_event`)
For file tools (tools whose `audit_target` comes from a file-path argument) add to the deny
event `path` (workspace-relative POSIX via `repo.safe_relpath` / `normalize_posix`; a repo
path, not redacted) and `existed: true|false` (`os.path.exists` at denial time). Nothing for
command tools.

### Step 2: target-gone settlement (`session.py`)
New `settle_gone_targets(ctx, slug, key) -> List[str]`: for each open, non-procedural denial
with `existed: true` and a `path` that no longer exists under the workspace root, append
`resolve` with `via: "target-gone"`, `note: "<path> no longer exists"`. Call it at the top of
`denial_blockers`, from `along start` (Step 4) and from `gates denials`. Idempotent.
A denied create (`existed: false`) and command denials are never settled this way.

### Step 3: owner session (`session.py`, `denial_status`)
Add `owner_active: bool` per item: a binding for `item["session"]` exists and its `slug` is
this slug; the current session key counts as active. `inherited = not owner_active`.
`denial_blockers` keeps blocking on all open / waiting items; its message tags inherited
ones (`inherited from session <short key>, <age>`). The session log "Disclosed Gate Denials"
section shows the same tag.

### Step 4: show at start (`commands/lifecycle.py`)
After binding: run `settle_gone_targets`, then list
`[d for d in session.denial_status(...) if d["state"] != DENIAL_RESOLVED]`. When non-empty print
`-> <n> unsettled gate denial(s) on this issue (they block wrap):` and per item
`<id> [<gate>] <target>  (session <short key>, <age>, active|inherited)`, then the settle
commands in the wording of `bug--gates-ack-approve-confusion`.

### Step 5: Stop attribution (`predicates.py`)
1. Failing test first (`tests/test_stop_gate_attribution.py` or the existing Stop-gate test
   module): sessions A and B bound to different issues; A's prompt sets its baseline; B writes
   `src/x.py` (PostToolUse), then B gets a new prompt; A's Stop -> today holds A with
   PLAN_REQUIRED for `src/x.py`. Expected: not held.
2. Fix: keep the writes of a session's previous turn alongside the current one: on
   `UserPromptSubmit` move `turn_writes` into `trace["prev_turn_writes"]` with
   `prev_turn_end` (now) before resetting; at Stop, also count another session's
   `prev_turn_writes` when its `prev_turn_end` is after this turn's start. Bounded to one
   previous turn; this session's own writes still always count.
3. If the test shows a different cause, revise the plan (`along plan revise`) before fixing.

### Step 6: `gates denials` output (`commands/gates.py`)
Per item add `session <short key> (active|inherited)`; `--json` gains `owner_active`, `path`,
`existed`. New state text `resolved (target-gone)`.

### Step 7: tests (`tests/test_anti_silent_fallback.py`)
- denial on an existing file, file deleted -> `resolved (target-gone)`, wrap passes;
- denied Write of a new file never created -> still open, wrap refuses;
- Bash denial never settles as target-gone;
- denial whose owner binding was removed -> listed as inherited, wrap still refuses, message
  says inherited;
- `along start` on an issue with an open denial prints it and says it blocks wrap.

### Step 8: docs
`docs/topic--runtime-hooks-and-gates.md` ("Gate denials": target-gone, inherited, start
output; "At turn end": previous-turn writes); `docs/topic--cli-reference.md` (`start`,
`gates denials`). New ADR via `/along-decision-sync` at wrap (target-gone settlement amends
ADR-2026-10-23).

### Step 9: verify
`python .along/scripts/test.py`.

## Out of scope
- Retroactive `path` / `existed` for denials recorded before this change: they never settle
  as target-gone.
- Changing who may settle a denial (that is `bug--gates-ack-approve-confusion`).
