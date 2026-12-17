# Plan: Ledger write into a missing or purged session directory

Execution Mode: Direct
Order: 13
Depends on: none (independent of Line B; no config keys involved)
Touches: scripts/alongkit/session.py, tests/test_session_ledger_dirs.py (new)

## Problem & Root Cause (verified in code)

- `session.append_event()` (`scripts/alongkit/session.py` ~1217-1238) opens `events_path(ctx, slug)` =
  `.along/.session/<slug>/events.jsonl` (`events_path()` ~1179, `get_session_dir()` ~175) in append mode
  without checking or creating the parent directory. When `.along/.session/<slug>/` does not exist, `open()`
  raises `FileNotFoundError` ([Errno 2]); the `except OSError` branch calls `_report_ledger_error()`
  (~1205), which prints to stderr AND increments `ledger_errors.json` in `.along/diagnostics/`.
- Every legitimate first writer creates the blackboard first: `init_session()` runs before the `approve`
  event in `commands/lifecycle.py` (~280-286), before `plan` in `session.record_plan()` (~1570-1576) and
  before `blackboard_patch` (~255-264). `record_event()` (~1241) goes through `bound_blackboard()` (~1104),
  which already returns `(None, None)` when the blackboard state is missing.
- The failing writes come from callers that hold a `(ctx, slug)` captured EARLIER and call
  `append_event()` directly after `along wrap` / `along scratch purge` removed the directory via
  `purge_session()` (~2278-2304, `shutil.rmtree(session_dir)`):
  - `hooks/predicates.py::_resolve_retried_denials()` (~580-612): the open denial stored `ctx` + `slug` at
    denial time; a later retry of the same target appends a `resolve` event to the purged slug.
  - `hooks/predicates.py` Stop-denial recording (~567-578) and forged-approval revocation (~1849).
  - `commands/gates.py` (~352 `resolve`, ~414 `ack`) and `session.settle_projection_denials()` (~1395-1416)
    for denial ids of an already wrapped slug.
- Consequence: a wrapped (closed) issue keeps accumulating `ledger_errors.json` entries (seen for
  `compact-dark-bottom-nav-contrast` and `openobserve-wal-preallocation`), and `closeout.closeout_status()`
  (~361, `session.ledger_errors(ctx).get(slug)`) reports "ledger write failed" for that slug.

Ticket note: the title says "events.jsonl directory"; the missing object is the session directory
`.along/.session/<slug>/`, not a directory named `events.jsonl`.

## Design / Decisions

1. Purged vs. missing is decided from the issue, not guessed from the path:
   - Session dir missing AND the issue `slug` is found in `ctx` with `status: in-progress` -> the directory
     was lost while the work is live (manual cleanup, interrupted purge). Create it
     (`os.makedirs(..., exist_ok=True)`) and append (REQ-1).
   - Session dir missing AND the issue is closed, done, missing, or not in progress -> the session was purged.
     Skip the write, print ONE notice per `(ctx, slug)` per process to stderr
     (`[Along] Ledger of '<slug>' skipped: its session was purged (wrapped or archived).`), return `None`,
     and do NOT call `_report_ledger_error()` (REQ-2).
   - The issue lookup (`entities.find_issue_by_slug`, lazy import as at ~1698) runs only on the rare
     missing-dir path, never on the hot path where the directory exists.
2. Why not always `makedirs`: recreating `.along/.session/<slug>/` for a wrapped issue would leave an orphan
   blackboard holding only `events.jsonl`, which `lifecycle.orphan_blackboards()` then flags in
   `along doctor`, and `purge_session()` would have to purge again. The ticket's REQ-2 forbids that.
3. Race: the directory can disappear between the check and `open()` (purge in a parallel process). A
   `FileNotFoundError` from `open()` is re-classified with the same rule (purged -> notice, no error);
   any other `OSError` (disk full, permission) keeps today's `_report_ledger_error()` path, so
   `tests/test_parallel_closeout.py::test_failed_write_is_reported` and `test_ledger_error_blocks` stay
   valid unchanged.
4. Stale entries: `purge_session()` drops the slug's entry from `ledger_errors.json` (new helper
   `_clear_ledger_error(repo_root, slug)`), so a wrapped slug no longer shows old errors. Existing stale
   entries for slugs that are already purged disappear the next time that slug is purged or never matter
   (closeout only reads entries of live blackboards). No migration of the diagnostics file.
5. `_compact_events()` (~1273) is only reached after a successful append, so it needs no change.

## Steps

### Step 1: Classify a missing session directory in `append_event()`
**Files**: `scripts/alongkit/session.py`
- Add `_PURGED_NOTICES: set` (module level) and `_session_dir_is_live(ctx, slug) -> bool`: lazy
  `from . import entities`; `iss = entities.find_issue_by_slug(ctx, slug)`; return
  `bool(iss) and iss.get("status") == "in-progress" and not iss.get("done")`; on `OSError`/`ValueError`
  return `False` (fail safe: skip, never create).
- Add `_notice_purged(ctx, slug)`: print the one-line notice to stderr once per `(realpath(ctx), slug)`.
- In `append_event()` before `open()`: `sdir = get_session_dir(ctx, slug)`; if `not os.path.isdir(sdir)`:
  if `_session_dir_is_live(ctx, slug)` -> `os.makedirs(sdir, exist_ok=True)`; else -> `_notice_purged()`
  and `return None`.
- Split the `except OSError` around `open()`: `except FileNotFoundError` -> if the session dir is now
  missing and not live, `_notice_purged()` and return `None`; otherwise fall through to
  `_report_ledger_error()`. Keep the docstring accurate (mention both outcomes).

### Step 2: Clear a slug's ledger error on purge
**Files**: `scripts/alongkit/session.py`
- Add `_clear_ledger_error(repo_root, slug)` next to `_report_ledger_error()` (~1205): load
  `ledger_errors()`, pop `slug`, rewrite with `textio.write_text` only if something changed; swallow
  `OSError` like the reporter does.
- Call it from `purge_session()` (~2300) after `unbind_slug()`.

### Step 3: Tests
**Files**: `tests/test_session_ledger_dirs.py` (new; hermetic temp repo, `ALONG_HOME` pointed at a temp dir,
same fixture style as `tests/test_parallel_closeout.py::LedgerFixture`)
- `test_append_recreates_missing_dir_for_in_progress_issue`: issue `in-progress`, `init_session`, remove
  `.along/.session/<slug>/`, `append_event(..., "edit", "src/a.py")` returns the event, file exists, no
  `ledger_errors` entry (acceptance 1).
- `test_purged_session_skips_without_ledger_error`: issue done, session purged via `purge_session()`,
  `append_event(..., "resolve", extra={...})` returns `None`, directory NOT recreated, `ledger_errors()`
  has no entry for the slug, stderr holds exactly one notice after two calls (acceptance 2).
- `test_resolve_retry_after_wrap_is_silent`: drive `predicates._resolve_retried_denials()` with an open
  denial whose `ctx`/`slug` points at a purged slug; no ledger error, the denial is still removed from the
  trace.
- `test_vanished_between_check_and_open`: patch `open` to raise `FileNotFoundError` with the dir absent and
  the issue closed -> no ledger error.
- `test_purge_clears_ledger_error`: seed `ledger_errors.json` with the slug, `purge_session()` -> gone.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_session_ledger_dirs.py tests/test_parallel_closeout.py tests/test_session_blackboard.py tests/test_session_wrap_partial.py tests/test_hooks_pi.py -q`
- `along graph-impact` on `session.append_event` / `purge_session` to confirm no other caller relies on the
  `ledger_errors` side effect for a missing directory.
- Manual: in a scratch repo, `along start`, `along wrap`, then retry a previously denied tool call; check
  `.along/diagnostics/ledger_errors.json` stays unchanged.

## Requirement -> Step map

| Requirement | Steps |
| --- | --- |
| REQ-1 writer creates the parent directory before appending | 1, 3 |
| REQ-2 purged session: skip with one notice, no ledger error | 1, 2, 3 |
| AC: append into missing session dir succeeds | 3 |
| AC: purged session produces no ledger error | 3 |

## Risks & Edge Cases

- An `in-progress` issue in a subproject: `append_event()` receives that subproject's `ctx`, and the lookup
  runs in that `ctx`, so the right `.along/ISSUES/` is searched.
- `ALONG_ISSUE_SLUG` runner sessions without a binding still go through `bound_blackboard()`, which refuses
  a missing blackboard; unchanged.
- A recreated directory holds only `events.jsonl` (no `state.json`); `bound_blackboard()` keeps returning
  `(None, None)` for it until `along start` re-inits, which is the current behavior for a live but
  stateless slug. `lifecycle.orphan_blackboards()` will not flag it because the issue is in progress.
- Issue lookup cost (`scan_issues`) only on the missing-dir path; acceptable for a hook.

## Open questions for the operator

- Q1: Should a recreated directory for an in-progress issue also get a fresh `state.json`
  (`init_session`)? Proposed default: no; recreate only the directory so the ledger is not lost, and let
  `along start` restore the blackboard.
