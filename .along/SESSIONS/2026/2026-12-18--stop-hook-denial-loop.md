---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-18
slug: stop-hook-denial-loop
agent: antigravity
branch: main
commit: f51d7bc0
summary: Exclude Stop denials from unresolved_gate_denial, skip self-recording unresolved_gate_denial, settle open Stop denials on passing Stop, enforce STOP_RETRY_MAX=2 consecutive Stop bound across runtimes, and skip stale activity traces and unnecessary tree_hash calls on Stop.
issues_advanced: []
issues_completed: [bug--stop-hook-denial-loop]
decisions: []
files: [.along/ISSUES/bug--stop-hook-denial-loop.md, .along/ISSUES/bug--stop-hook-denial-loop/plan.md, scripts/alongkit/hooks/adapters/claude.py, scripts/alongkit/hooks/adapters/generic.py, scripts/alongkit/hooks/adapters/pi.py, scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/models.py, scripts/alongkit/hooks/predicates.py, tests/test_anti_silent_fallback.py]
---

# Session: Stop hook denial loop

## Summary
Exclude Stop denials from unresolved_gate_denial, skip self-recording unresolved_gate_denial, settle open Stop denials on passing Stop, enforce STOP_RETRY_MAX=2 consecutive Stop bound across runtimes, and skip stale activity traces and unnecessary tree_hash calls on Stop.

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

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Research

#### Research Notes: bug--stop-hook-denial-loop (Order 5)

##### Verified Symbol Locations (post-Order 2 commit 5386682d)
- `scripts/alongkit/hooks/predicates.py`:
  - `_record_stop_denial` (line 533): records Stop denial in `stop_denials` and appends ledger `deny` with `tool: "Stop"`.
  - `stop_denials` (line 649): reads `stop_denials` from trace. Note pre-existing defect: line 662 maps any state != `"acked"` (including `"resolved"`) to `session.DENIAL_OPEN` and hardcodes `"via": None`. Out of plan scope; report in review/summary.
  - `approve_stop_denials` (line 708): resolves Stop denials in trace + ledger (`via="user-approval"`).
  - `record_tool_activity` (line 761): `USER_PROMPT_SUBMIT` branch starts at line 774 (owned by Order 2).
  - `check_mutation_authorization` (line 1898): Stop branch starts at line 1950; forged-approval block lines 1953-1955 (Order 2); other-session scan lines 1990-1997; message tail from line 2027 (Order 6).
  - `check_unresolved_denials` (line 2294): `held` comprehension at lines 2312-2313.
  - `check_test_before_stop` (line 2325): `testruns.tree_hash(repo_root)` at line 2355, before trace load at line 2359.
- `scripts/alongkit/hooks/engine.py`:
  - `HookEngine.evaluate` (line 57): enforcing branch at line 116, `record_gate_denial` at line 117.
  - `record_tool_activity` called only on allowed events at line 159.
- `scripts/alongkit/hooks/models.py`: shared by `engine.py` and adapters; add `STOP_BOUND_PREFIX`.
- `scripts/alongkit/hooks/adapters/claude.py`: `format_response` (line 170), `stop_hook_active` branch at line 188. `dsh.py` subclasses `ClaudeCodeAdapter`.
- `scripts/alongkit/hooks/adapters/codex.py`: `format_response` (line 307), `stop_hook_active` branch at line 327. Already handles `result.notice` on STOP at line 344 (`json.dumps({"systemMessage": result.notice})`). No edit required in `codex.py` to avoid dead code.
- `scripts/alongkit/hooks/adapters/generic.py`: `format_response` (line 330). `opencode.py` subclasses `GenericCliAdapter`.
- `scripts/alongkit/hooks/adapters/pi.py`: `format_response` (line 225).
- `scripts/alongkit/session.py`: `last_user_prompt_at` (line 515), `_iso_to_epoch` (line 528), `denial_status` (line 1331; already preserves `tool`).
- `scripts/alongkit/hooks/default_gates.yaml`: gate id is `unresolved_gate_denial` (line 232).

##### Subtle Observations / Risks Noted
1. `predicates.stop_denials()` line 662 returns `DENIAL_OPEN` for `"resolved"` items (affects unbound `along gates denials` only; bound sessions read `session.denial_status()` first in `gates.py:271`).
2. Step 2 transitions all `state != "resolved"` items (including `"acked"`) to `"resolved"` on a passing Stop. For `require_plan_approval`, if Stop 2 passes because the denial was `"acked"` and Stop 3 runs in the same turn with the same unapproved changes, `state == "acked"` is no longer true and `_record_stop_denial` deduplicates by `did`. Matches the explicit plan spec and Risks & Edge Cases note.
3. `codex.py` line 344 already emits `json.dumps({"systemMessage": result.notice})` for Stop notices. Leave `codex.py` untouched instead of adding an unreachable branch.

### Execution Trace

#### Execution Trace: stop-hook-denial-loop
- 2026-12-18T22:18:12Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-18T22:20:01Z step 1: pending -> in-progress
- 2026-12-18T22:20:05Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-18T22:20:18Z step 1: in-progress -> passed
- 2026-12-18T22:20:18Z step 2: pending -> in-progress
- 2026-12-18T22:20:28Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-18T22:20:53Z step 2: in-progress -> passed
- 2026-12-18T22:20:53Z step 3: pending -> in-progress
- 2026-12-18T22:21:02Z edit scripts/alongkit/hooks/models.py
- 2026-12-18T22:21:03Z edit scripts/alongkit/hooks/engine.py
- 2026-12-18T22:21:04Z edit scripts/alongkit/hooks/adapters/claude.py
- 2026-12-18T22:21:05Z edit scripts/alongkit/hooks/adapters/generic.py
- 2026-12-18T22:21:06Z edit scripts/alongkit/hooks/adapters/pi.py
- 2026-12-18T22:21:17Z step 3: in-progress -> passed
- 2026-12-18T22:21:18Z step 4: pending -> in-progress
- 2026-12-18T22:21:26Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-18T22:21:38Z step 4: in-progress -> passed
- 2026-12-18T22:21:38Z step 5: pending -> in-progress
- 2026-12-18T22:21:52Z edit tests/test_anti_silent_fallback.py
- 2026-12-18T22:22:48Z step 5: in-progress -> passed
- 2026-12-18T22:22:57Z edit .along/ISSUES/bug--stop-hook-denial-loop.md
- 2026-12-18T22:22:58Z edit .along/ISSUES/bug--stop-hook-denial-loop/plan.md
- 2026-12-18T22:26:16Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - Stop denials out of the tool-denial gate

##### Diff & Scope Audit
- `scripts/alongkit/hooks/predicates.py`:
  - `_record_stop_denial()`: returns early when `gate == "unresolved_gate_denial"` (D2).
  - `check_unresolved_denials()`: excludes `d.get("tool") == "Stop"` from `held` (D1).
- Ledger `deny` event for other Stop denials is preserved.
- Order 2 and Order 6 sections are untouched.

##### Checks
- `python -m py_compile scripts/alongkit/hooks/predicates.py`: PASS (exit 0).
- Targeted tests run together after Step 2 per plan Command 1.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: DEFERRED (planned after Step 2 per plan Command 1)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, D1, D2]
- Blast Radius: EXECUTED (PASS) [code-review-graph checked on engine.py]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - A passing Stop settles open Stop denials

##### Diff & Scope Audit
- `scripts/alongkit/hooks/predicates.py`:
  - Extracted `_settle_stop_denials(repo_root, key, ids, via, note="")` from `approve_stop_denials()`, supporting `ids=None` to settle all unresolved Stop denials and omitting `note` when empty.
  - `approve_stop_denials()` delegates to `_settle_stop_denials(repo_root, key, ids, "user-approval", reason or "User approved")`.
  - Added `HookEventType.STOP` branch at top of `record_tool_activity()` (above Order 2's `USER_PROMPT_SUBMIT` block) to settle open `stop_denials` (`via: "stop-passed"`) and clear `stop_streak` (saving only when present).

##### Pre-Existing Observations Noted (Out of Plan Scope)
- `predicates.stop_denials()` maps any state other than `"acked"` (including `"resolved"`) to `DENIAL_OPEN` and hardcodes `"via": None`; bound sessions read `session.denial_status()` first in `gates.py:271`, so only unbound `along gates denials` is affected.
- Per plan D3 and Risks & Edge Cases, transitioning `"acked"` `require_plan_approval` Stop denials to `"resolved"` on a passing Stop means a subsequent Stop in the same turn with identical unapproved changes would not see `state == "acked"`.

##### Checks
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_anti_silent_fallback.py tests/test_autonomous_gate_profile.py -q`: PASS (69 tests in 13.109s, OK).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [69 tests, test_anti_silent_fallback.py + test_autonomous_gate_profile.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, D3]
- Blast Radius: EXECUTED (PASS) [code-review-graph checked on engine.py]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - Engine bound on consecutive Stops

##### Diff & Scope Audit
- `scripts/alongkit/hooks/models.py`: added `STOP_BOUND_PREFIX = "[Along] Not enforced again this turn"`.
- `scripts/alongkit/hooks/engine.py`:
  - Added `STOP_RETRY_MAX = 2` (constant, no config key per Order 8 rule).
  - Added `HookEngine._stop_bound()` called inside `if self.config.is_enforcing(gate.name):` right after `record_gate_denial()`, loading trace after denial recording so `stop_denials` is preserved.
  - Emits ALLOW with `notice = f"{STOP_BOUND_PREFIX}: {result.reason}"` and records audit entry with mode `"stop-bound"` once `count > STOP_RETRY_MAX`.
- `scripts/alongkit/hooks/adapters/claude.py`: emits `{"systemMessage": result.notice}` on Stop ALLOW with notice (inherited by `dsh.py`). Existing `stop_hook_active` branch unchanged.
- `scripts/alongkit/hooks/adapters/codex.py`: verified line 344 already emits `{"systemMessage": result.notice}` for Stop ALLOW with notice; left untouched to avoid dead duplicate code. Existing `stop_hook_active` branch unchanged.
- `scripts/alongkit/hooks/adapters/generic.py` (inherited by `opencode.py`) and `scripts/alongkit/hooks/adapters/pi.py`: emit `(0, result.notice)` when `result.notice` starts with `STOP_BOUND_PREFIX`.

##### Checks
- `python -m py_compile` on all 5 edited files: PASS (exit 0).
- Adapter & hook test suites run after Step 5 per plan Command 2.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: DEFERRED (planned after Step 5 per plan Command 2)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2, D4]
- Blast Radius: EXECUTED (PASS) [code-review-graph checked on engine.py]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - Stop stays fast

##### Diff & Scope Audit
- `scripts/alongkit/hooks/predicates.py`:
  - `check_test_before_stop()`: loads activity trace and checks `has_source_edits` / `has_doc_edits` before calling `testruns.tree_hash(repo_root)`, returning `None` early when nothing is owed. `testruns.tree_hash()` itself is unchanged.
  - `check_mutation_authorization()` Stop branch other-session scan: computes `turn_epoch` once via `session.last_user_prompt_at()` and `session._iso_to_epoch()` (reusing existing helper), skipping files with `mtime < turn_epoch` and reading on `OSError`. Order 2's forged-approval block and Order 6's message tail are untouched.

##### Checks
- `python -m py_compile scripts/alongkit/hooks/predicates.py`: PASS (exit 0).
- Full `git diff` inspected on `predicates.py`: minimal, strictly scoped to Steps 1, 2, 4.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: DEFERRED (new perf tests in Step 5, run in Command 2)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [ACCEPT-2, D5]
- Blast Radius: EXECUTED (PASS) [code-review-graph checked on engine.py]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Review: Step 5 - Regression tests, lint, and typography

##### Diff & Scope Audit
- `tests/test_anti_silent_fallback.py`:
  - Added `_DenyStop(BaseGate)` next to `_DenyTarget`.
  - Added `TestStopLoop` with all 6 required tests:
    - `test_stop_denial_does_not_hold_next_stop`
    - `test_unresolved_gate_records_no_stop_denial`
    - `test_consecutive_unmet_stops_terminate`
    - `test_claude_adapter_reports_bound_notice`
    - `test_stop_skips_tree_hash_when_nothing_owed`
    - `test_stop_fixture_under_ten_seconds` (records current user prompt, writes 300 1-day-old trace files, asserts zero reads of stale traces and elapsed < 10.0s; measured 0.328s)
- Zero existing tests modified (`test_bound_stop_denial_ack_lifecycle` and `test_stop_time_revocation_under_held_state_lock` untouched and green).

##### Checks
- Core & denial batch (`test_anti_silent_fallback.py`, `test_autonomous_gate_profile.py`, `test_gate_friction.py`, `test_hooks_core.py`): PASS (114 tests in 17.544s; `test_stop_fixture_under_ten_seconds elapsed: 0.328s`).
- Adapter batch (`test_hooks_claude.py`, `test_hooks_codex.py`, `test_hooks_generic.py`, `test_hooks_dsh.py`, `test_hooks_pi.py`, `test_opencode_runtime.py`): PASS (130 tests in 15.411s).
- `python scripts/along_exec.py lint` (7 modified files): PASS (all checks passed).
- `python scripts/along_exec.py sanitize`: PASS (1656 files scanned, no banned characters).
- Full test suite delegated to `python scripts/along_exec.py wrap` (final gate runs once per session instructions).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [114 core/denial + 130 adapter tests; full suite runs in wrap]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, ACCEPT-1, ACCEPT-2, ACCEPT-3]
- Blast Radius: EXECUTED (PASS) [code-review-graph checked]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)
