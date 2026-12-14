# Plan: Preserve plan approval on scratch restart and deduplicate procedural gate denials

Execution Mode: Direct

## Goal
Fix three interacting defects in session restart, plan-approval phase checks, and procedural gate denial logging for `bug--scratch-restart-and-denial-dedup`:
1. Preserve `phase: "execution"` and `plan_approved: true` on `along scratch init --restart` (`force_restart=True`) when the bound session or `issue_plan_state` already holds a valid plan approval on this machine, keeping `events.jsonl` consistent.
2. Deduplicate `procedural=True` gate denials by `(gate, digest)` in `events.jsonl` without polluting `trace["open_denials"]` or allowing retry-based resolution of procedural denials.
3. Prevent `check_mutation_authorization` from returning `ASK`/`DENY` when an already-approved issue plan (`PLAN_READY`) is active and `state.json` is in default `"inquiry"` phase (while preserving phase blocking for explicit non-edit phases like `"planning"` and `"review"`), and ensure `along scratch approve`, `along scratch phase --approve`, and `along scratch update --approve` emit ledger `approve` events.

## Planned Changes

### 1. `scripts/alongkit/session.py`
- In `_init_session_unlocked(...)`:
  - When `force_restart=True`, check `preserve_approval = (issue_plan_state(repo_root, slug) == PLAN_READY) or is_plan_approved(repo_root, slug=slug, key=key)`.
  - If `preserve_approval` is True, initialize `state["phase"] = "execution"` and `state["plan_approved"] = True` instead of `DEFAULT_PHASE` / `False`.
  - After saving `state.json`, if `preserve_approval` is True and either `existing_state` did not have `plan_approved=True`, `events.jsonl` has no `approve` event, or there are open procedural denials in `denial_status(repo_root, slug)`, emit `append_event(repo_root, slug, key, "approve")` so the event ledger and Stop-gate tamper check stay consistent.

### 2. `scripts/alongkit/hooks/predicates.py`
- In `_record_denial_event(...)`:
  - When `procedural=True`, deduplicate against a dedicated `trace["procedural_denials"]` list (capped at `OPEN_DENIALS_MAX`) keyed by `(gate, digest, ctx, slug)`.
  - If a matching entry exists in `procedural_denials`, verify via `session.denial_status(ctx, slug)` whether its `id` is still `DENIAL_OPEN`: if still open, return without appending a duplicate `deny` event; if already settled (e.g. by a later `approve`), prune settled entries for `(ctx, slug)` and record the new denial.
  - Record new procedural denials into `trace["procedural_denials"]` (leaving `trace["open_denials"]` untouched so retry resolution and existing `open_denials == []` invariants remain intact).
- In `check_mutation_authorization(...)`:
  - When `session.is_plan_approved(repo_root, slug=slug, key=key)` is True, also allow mutation when `phase == session.DEFAULT_PHASE and session.issue_plan_state(repo_root, slug) == session.PLAN_READY`, while keeping explicit non-edit phases (`"planning"`, `"review"`) blocked.

### 3. `scripts/alongkit/commands/scratch.py`
- In `handle_scratch_command(...)`:
  - In `approve` / `plan-approve`, `phase --approve`, and `update --approve`, emit `session.append_event(repo_root, slug, session.current_session_key(), "approve")` after updating session state so procedural denials settle and the ledger stays consistent with `along plan approve` and `along start`.

### 4. Automated Tests
- `tests/test_session_blackboard.py`:
  - Test `init_session(..., force_restart=True)` (and `along scratch init <slug> --steps N --restart`) after `along start` on an approved issue plan preserves `phase: "execution"` and `plan_approved: True` and keeps the ledger consistent.
  - Test `along scratch phase <slug> execution --approve` emits an `approve` ledger event.
- `tests/test_anti_silent_fallback.py`:
  - Test repeated `procedural=True` gate denials on the same `(gate, digest)` deduplicate to a single `deny` event in `events.jsonl` while keeping `trace["open_denials"] == []`, and still settle on `approve` (and re-record if a new denial occurs after settlement).
  - Test `HookEngine.evaluate` with `AntigravityAdapter` (`runtime="antigravity"`) and an approved issue plan (`PLAN_READY`) does not emit spurious `ASK` denials even if `state.json` is in default `"inquiry"` phase.

## Verification
- Run `python .along/scripts/test.py` (full suite) and confirm all existing and new tests pass.
- Run `along sanitize` / `along lint` checks before commit/wrap.
