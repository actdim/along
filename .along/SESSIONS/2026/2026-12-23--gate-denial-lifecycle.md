---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: gate-denial-lifecycle
agent: claude-code
branch: main
commit: 2f47516c
summary: Gate denials record file targets and settle as target-gone; ended sessions' denials are tagged inherited and still block; along start lists unsettled denials; gates denials shows the owner; Stop excuses another session's previous-turn writes.
issues_advanced: []
issues_completed: [feat--gate-denial-lifecycle]
decisions: []
files: [docs/topic--cli-reference.md, docs/topic--runtime-hooks-and-gates.md, scripts/alongkit/commands/gates.py, scripts/alongkit/commands/lifecycle.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/session.py, tests/test_anti_silent_fallback.py, tests/test_gates_traceability.py]
---

# Session: Gate denial lifecycle

## Summary
Gate denials record file targets and settle as target-gone; ended sessions' denials are tagged inherited and still block; along start lists unsettled denials; gates denials shows the owner; Stop excuses another session's previous-turn writes.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |
| 6 | Step 6 | passed | 0 | yes |
| 7 | Step 7 | passed | 0 | yes |
| 8 | Step 8 | passed | 0 | yes |
| 9 | Step 9 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: gate-denial-lifecycle
- 2026-12-23T12:31:16Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T12:31:48Z step 1: pending -> in-progress
- 2026-12-23T12:32:16Z edit scripts/alongkit/hooks/predicates.py (x3)
- 2026-12-23T12:33:19Z edit scripts/alongkit/session.py (x3)
- 2026-12-23T12:34:02Z edit scripts/alongkit/commands/lifecycle.py (x2)
- 2026-12-23T12:36:32Z edit scripts/alongkit/commands/gates.py (x2)
- 2026-12-23T12:36:44Z edit scripts/alongkit/hooks/predicates.py (x2)
- 2026-12-23T12:37:11Z edit tests/test_gates_traceability.py
- 2026-12-23T12:38:05Z edit tests/test_anti_silent_fallback.py (x2)
- 2026-12-23T12:38:40Z edit scripts/alongkit/session.py
- 2026-12-23T12:39:09Z edit tests/test_anti_silent_fallback.py
- 2026-12-23T12:40:00Z edit docs/topic--runtime-hooks-and-gates.md (x2)
- 2026-12-23T12:40:07Z edit docs/topic--cli-reference.md (x2)
- 2026-12-23T12:41:28Z step 1: in-progress -> passed
- 2026-12-23T12:41:31Z step 2: pending -> passed
- 2026-12-23T12:41:33Z step 3: pending -> passed
- 2026-12-23T12:41:36Z step 4: pending -> passed
- 2026-12-23T12:41:38Z step 5: pending -> passed
- 2026-12-23T12:41:41Z step 6: pending -> passed
- 2026-12-23T12:41:43Z step 7: pending -> passed
- 2026-12-23T12:41:45Z step 8: pending -> passed
- 2026-12-23T12:41:48Z step 9: pending -> in-progress
- 2026-12-23T12:47:36Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-23T12:51:58Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-23T12:56:56Z test pass (Pre-Commit Quality Gate)
- 2026-12-23T12:57:26Z step 9: in-progress -> passed

### Review step-1

#### Review: Step 1 - record path facts

VERDICT: PASS

`predicates._denial_path_facts` adds `paths` (relative to the issue's context root, POSIX) and `existed` to file-tool deny events; shell tools get none. `session.EVENT_EXTRA_FIELDS` gained `paths`, `existed` (the ledger dropped unknown fields; caught by the first test run). Test: `TestDenialLifecycle` asserts `(["src/old.py"], [True])` and `(["src/new.py"], [False])`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [static search: record_event readers ignore unknown fields]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - target-gone settlement

VERDICT: PASS

`session.settle_gone_targets(ctx, slug, key)`: settles open / acked, non-procedural denials whose recorded paths all existed and none exists now (`resolve` via `target-gone`, note `<path> no longer exists`); idempotent (resolved items skipped). Called by `denial_blockers` (wrap, `issue done`, closeout), `along start`, `along gates denials`. Denied creates, shell denials and old records without paths are never settled. Tests: deleted target -> resolved (target-gone), blockers and closeout empty; denied create stays open and wrap refuses.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [static search: denial_blockers callers]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - owner session

VERDICT: PASS

`denial_status` adds `owner_active` / `inherited` (`_owner_active`: the current session, or a binding of the recording session that names the issue; one binding read per session). Blocking unchanged. `format_denials(..., owner=True)` tags `inherited from session <key>, <age>` in `denial_blockers`; the session log section adds `inherited from session <key>`. Helpers `short_session`, `denial_age`, `denial_owner_text`. Test: binding removed -> inherited, blocker text and session log carry the tag, still blocks. Existing session-log assertion (own session) unchanged.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [static search: format_denials callers keep the default]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - show at start

VERDICT: PASS

`commands/lifecycle._print_unsettled_denials` runs after binding: settles gone targets, then prints `<n> unsettled gate denial(s) on this issue (they block wrap):`, one line per item (id, gate, target, session, age, active / inherited, ack state) and the settle line with `session.DENIAL_SETTLE_HINT`. Nothing printed when none. Test: `handle_start_command` output names the id, the session, `along gates ack` and `along gates approve`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: DEGRADED (PASS) [static search]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Review: Step 5 - Stop attribution

VERDICT: PASS

Failing test first: `TestStopUntracedChanges.test_other_session_write_excused_after_it_starts_a_new_turn` (B writes `src/b_file.py`, B gets a new prompt, A's Stop). It failed with the fix stashed (1 failed) and passes with it: the cause named in the plan was the real one. Fix: `UserPromptSubmit` keeps `prev_turn_writes` + `prev_turn_end`; Stop also excuses another session's previous-turn writes when that turn ended after this turn started. The same test checks that an untraced file still counts. Existing Stop attribution tests green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted, with and without the fix]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-5]
- Blast Radius: DEGRADED (PASS) [static search: turn_writes readers]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-6

#### Review: Step 6 - gates denials output

VERDICT: PASS

`along gates denials` settles gone targets first, prints `resolved (<via>)` (already generic: target-gone, gate-removed, retry, ...) and, for ledger denials, `session <key>, <age>, active|inherited`; `--json` carries `owner_active`, `inherited`, `paths`, `existed` from `denial_status`. Stop denials (no owner fields) print as before. Tests: `resolved (target-gone)`, `resolved (gate-removed)`, `inherited`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-4]
- Blast Radius: DEGRADED (PASS) [static search]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-7

#### Review: Step 7 - tests

VERDICT: PASS

New `TestDenialLifecycle` in `tests/test_anti_silent_fallback.py` (5 tests: target-gone + closeout clear, denied create stays open + wrap refuses, inherited still blocks with tags in blockers / listing / session log, start prints denials with the settle wording, removed gate shows `resolved (gate-removed)`) and the two-session Stop test in `tests/test_gates_traceability.py`. The shell-denial case was dropped by plan revision 2. 63 tests in both modules green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-5]
- Blast Radius: SKIPPED (tests only)
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-8

#### Review: Step 8 - docs

VERDICT: PASS

`docs/topic--runtime-hooks-and-gates.md`: "Gate denials" gains the lifecycle (paths / existed, target-gone, inherited, start output); "At turn end" gains previous-turn writes. `docs/topic--cli-reference.md`: `along start` "Unsettled denials" bullet; `along gates denials` states and owner fields; dates bumped. No ADR: target-gone is one more `resolve` source inside ADR-2026-10-23. `along sanitize` clean.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (docs only)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [AC: docs updated]
- Blast Radius: SKIPPED (docs only)
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)

### Review step-9

#### Review: Step 9 - verify

VERDICT: PASS

First full run: 3 failures, all from this change: `test_alongkit` canonical-path gate (a raw `os.path.relpath` in `_denial_path_facts`; replaced by `repo.safe_relpath`, absolute result = other drive, skipped) and `test_test_runner` affected mode (its subset ran the same failing test). After the fix the commit gate ran the full suite via `.along/scripts/test.py`: all passed. Commit 2f47516c.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py, full]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-5]
- Blast Radius: DEGRADED (PASS) [static search]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)
