# Plan: Stop hook uncommitted false positives

Execution Mode: Direct (two predicates in one module, one helper in `closeout.py`, regression tests; no protocol or doc-contract change).

## 1. Facts (read 2026-12-23)

- `scripts/alongkit/hooks/predicates.py:1991` `check_uncommitted_wrap_before_stop`: for every entry of
  `closeout.done_issues_attribution(repo_root)` it calls `dirty()`, true when any path in
  `files` + `entity_files` is in `closeout.git_changes(repo_root)`. No check of when the path was last
  committed or by whom.
- `scripts/alongkit/closeout.py:191` `done_issues_attribution`: for each `ISSUES/done/*.md` collects
  files from `session.attributed_files(ctx, slug)` (when a session state exists) and from every session
  log `SESSIONS/<year>/<date>--<slug>.md` via `_session_log_files`. Projections are not filtered.
- Session logs naming currently changed paths (grep, 2026-12-23): `docs/topic--setup-and-workflow.md` 36
  issues, `.along/ISSUES.md` 27, `.github/workflows/tests.yml` 3. `along session list` at the same moment:
  1 issue, 3 attributed paths, 2 unattributed.
- `predicates.py:1463-1522` (Stop branch of `check_plan_approval`): `turn_changes =
  turnstate.changed_since(repo_root, baseline)`; paths are dropped as foreign only when another
  session's activity trace lists them in `turn_writes`, or in `prev_turn_writes` when that turn ended
  inside this one; traces whose file mtime is older than the turn start are skipped (line 1501).
- Existing tests: `tests/test_session_records.py:455-485` (uncommitted-wrap warning, own vs other session).

## 2. Design

### 2.1 Uncommitted-wrap warning (REQ-1, REQ-2, REQ-4)

1. New helper `closeout.closing_commit(repo_root, key)`: newest commit whose message carries the issue
   binding (`(refs #<slug>)`, the format `along commit` writes) or that added `ISSUES/done/<key>.md`;
   `None` when not found. One `git log` per call, memoised per hook run.
2. In `done_issues_attribution`, drop projection paths (`ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md`,
   `docs/INDEX.md`, each per context) from `files` and `entity_files`. The list comes from the existing
   projection registry (the one `projection-protection` uses), not a new literal.
3. In `dirty()`, a path counts only if it is changed now AND it was not committed at or after the
   issue's closing commit (`git log -1 --format=%H <closing>..HEAD -- <path>` empty means the path has
   not been committed since closing, so the current change can still be the issue's leftover).
   Closed issue with no closing commit found: keep today's behaviour (warn), so real leftovers are
   still caught.
4. "Other sessions" line: count derived from the same attribution `along session list` uses
   (live session states), done issues only when step 3 still marks them dirty.

### 2.2 Stop-time plan gate (REQ-3)

1. First reproduce: test with two session keys; session B writes a governed file (recorded in its
   trace) during session A's turn, then A's Stop runs. Check which branch lets the path through
   (B's trace skipped by the mtime check at line 1501, `turn_writes` rotated into `prev_turn_writes`
   with `prev_turn_end` before A's turn start, or B's write not traced at all).
2. Fix at that point. Additional guard: a path is foreign when it is attributed to another live session's
   issue (`session.attributed_files`) and absent from this session's own writes (`mine_keys`), whatever
   the trace window says.
3. The ack/denial-id flow is unchanged.

## 3. Steps

1. `along start stop-hook-uncommitted-false-positives` (after approval and the user's go-ahead).
2. Regression tests first (red): four tests matching the acceptance criteria, in
   `tests/test_session_records.py` (uncommitted-wrap) and the existing plan-gate test module
   (Stop-time foreign path).
3. Implement 2.1 in `closeout.py` and `predicates.py`.
4. Reproduce and fix 2.2 in `predicates.py`.
5. Update `docs/topic--runtime-hooks-and-gates.md` where it describes the Stop warnings
   (what counts as uncommitted; projections excluded; foreign-path rule).
6. Verify (section 4), commit via `/along-commit`, wrap.

## 4. Verification

- `python .along/scripts/test.py` green; the four new tests fail before step 3/4 and pass after.
- Manual check on this repo: with the 5 dirty paths of 2026-12-23 (or an equivalent setup), the Stop
  hook of a read-only session reports no PLAN_REQUIRED and the "other session" count equals
  `along session list`.
- `along lint` clean.

## 5. Risks

- Missing a real leftover: a closed issue whose follow-up commit forgot the `(refs #slug)` binding has no
  closing commit found; fallback keeps warning (step 2.1.3).
- `git log` cost at Stop: bounded by the number of done issues with a currently dirty path, memoised.
