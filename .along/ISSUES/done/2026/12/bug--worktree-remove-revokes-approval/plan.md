# Plan: keep plan-approval evidence across worktree removal

Issue: `bug--worktree-remove-revokes-approval` (priority high).
Execution Mode: Role-Based (touches the core gate engine `scripts/alongkit/hooks/predicates.py` plus `session.py` and `worktree.py`; more than 3 files across subsystems).

## 1. Current state
- `along start <slug> --worktree` links the worktree session dir `.along/worktrees/<slug>/.along/.session/<slug>` to the primary `.along/.session/<slug>` (`worktree.link_environment`, step 4). The ledger (`events`) and `state.json` therefore physically live in the primary checkout.
- The agent binding (`session.bind_session`, stored under `binding_root`) records `context` relative to `binding_root`. When the session is (re)bound or approved from inside the worktree, that context is `.along/worktrees/<slug>`.
- `hooks/predicates.py::_revoke_forged_approval` resolves the baseline ctx (`approval_bl["ctx"]`) and the binding ctx (`session.binding_context`) and calls `_approved_since(ctx, slug, ...)` -> `session.load_events(ctx, slug)`.
- `worktree.remove_worktree` deletes `.along/worktrees/<slug>`. After that both ctx paths point at a directory that no longer exists: `load_events` returns nothing, so the approval made earlier in the turn has no `approve` event and is judged forged. `session.append_event` on the same missing ctx prints `Ledger of '<slug>' skipped: its session was purged (wrapped or archived).` because `_session_dir_is_live` cannot resolve the issue in a missing ctx. The ledger itself was never deleted; it is just looked up in the wrong place.
- Hypothesis to confirm first with a failing test (step 2.1): if the reproduction shows the primary ledger really lost the `approve` event, REQ-1 is handled by `_flush_session_state` / move instead, and steps 2.2-2.3 adapt.

## 2. Change
1. Reproduction test (in `tests/test_worktree.py` or a new `tests/test_worktree_approval.py`): temp git repo with an in-progress issue and a plan; create the worktree; bind a session with context `.along/worktrees/<slug>`; record a turn baseline (`plan_approved: false`); approve via the CLI path that appends the `approve` event; `remove_worktree`; run the Stop-time revoke check. Today it revokes; after the fix it must not.
2. One resolver for vanished worktree contexts in `session.py`: `resolve_context(repo_root, ctx)` returns the primary checkout when `ctx` is (or was) `<primary>/.along/worktrees/<slug>` and no longer exists; otherwise `ctx` unchanged. Use it in `binding_context`, and in `_revoke_forged_approval` for the baseline ctx, so ledger and state reads land in the primary `.along/.session/<slug>`.
3. `worktree.remove_worktree` (REQ-1, REQ-3): before deleting the directory, rebind every binding whose context is the removed worktree to the primary checkout (context `.`), keeping `plan_approved` / `approved_slug` and the approval record (`session.mark_approval` data), so `along plan status` in the parent reads the approval as confirmed on this machine. Also copy back any non-linked session dir (existing `_flush_session_state`).
4. Distinct outcome in `_revoke_forged_approval` (REQ-2): when a ctx still cannot be resolved to an existing session dir (ledger missing, issue in progress), do not revoke; return a warning naming the slug and the missing ledger path, with the `along plan status <slug>` / `along plan approve <slug>` hint. Revocation stays for the case ledger present and no `approve` event since `turn_start`.
5. `_notice_purged` / `append_event`: when the ctx is a removed worktree, resolve it (step 2) instead of reporting "purged".
6. Docs: `docs/topic--runtime-hooks-and-gates.md`, plan-approval section: approval evidence lives in the primary session dir; worktree removal rebinds to the primary; a missing ledger is reported, not treated as forgery.

## 3. Verification
- New tests: approve in worktree + merge + remove in one turn -> no revoke, `along plan status` confirmed in the parent (REQ-1, REQ-3); forged case (front matter / state flipped, ledger present, no `approve` event) -> still revoked; missing ledger -> distinct message, no revoke (REQ-2).
- Existing suites: `python .along/scripts/test.py tests/test_worktree.py tests/test_start_guard.py -q`, the predicate/gate tests (`grep -l _revoke_forged_approval tests/`), then the full suite `python .along/scripts/test.py -q`. Failures not caused by this change are reported and filed, not fixed here.

## 4. Close
- Commit via `/along-commit` (refs #worktree-remove-revokes-approval).
- `along wrap worktree-remove-revokes-approval --summary "..." --no-decisions`.
