# Plan: bug--wrap-commits-foreign-state-projections

## Execution Mode
Role-Based (`along-team`). The change touches the core wrap and closeout engines
(`scripts/alongkit/lifecycle.py`, `scripts/alongkit/closeout.py`), the committer
(`scripts/along_commit.py`), two test files and one doc: more than 3 files across subsystems.
The steps below are ordered so each one can be implemented, reviewed and tested on its own.

## Context (verified against the code on 2026-12-09)

`lifecycle._auto_commit_wrapped_work` (lifecycle.py ~945-1091) builds the wrap commit from:
attributed deliverables (`closeout.resolve_attributed_paths`), entity files, every dirty file in
`closeout.WRAP_STATE_PROJECTION_FILES` (`.along/ISSUES.md`, `.along/HISTORY.md`,
`.along/PROTOCOL.md`), managed-only `AGENTS.md` changes, and KB indexes that pass
`closeout.filter_safe_projections`. It then calls `along_commit.py <msg> -i <slug> --paths ...`,
which runs `git add -- <paths>` and commits the **whole index**.

What already protects us (do not rebuild it):
- `along_commit.py` step 5a calls `gitgates.sync_index_projections`, which recompiles
  `.along/ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md` from the git index and stages that blob.
  So a board row for another session's untracked ticket never reaches HEAD (confirmed by commit
  `142cdc9`). **Gap:** the step is skipped when `-n` (`skip_tests`) is passed, and wrap passes
  `-n` when `--no-verify` is used.
- `closeout.plan_closeout` already holds back a changed file that is also attributed to an
  issue not being closed (`held`). `along session close` is therefore safe for shared
  attributed files; `along wrap` has no such check.

What is still broken:
1. `.along/PROTOCOL.md`: wrap never writes it (only `along init` / `along update` do,
   `scaffold.REFERENCE_DOC_RELPATH`). It is staged so that an `along update` run mid-session is
   committed (`tests/test_wrap_engine_writes.py::test_managed_agents_and_reference_are_committed`
   must keep passing). But when its tracked source `skills/along-init/protocol-reference.md` is
   dirty and not committed, the commit puts the rendered file ahead of its source and
   `tests/test_skills_and_scripts.py::test_03b2_protocol_reference_matches_its_source` fails at
   HEAD (what happened in `118ca3a`).
2. `.along/HISTORY.md`: staged whole, so lines another session appended go into this commit.
3. Attributed files that another open issue's ledger also attributes are staged whole by wrap.
4. Board sync is skipped under `-n` (see above).

## Decisions (for approval)
- **D1 (REQ-3), recommended:** a shared attributed file is left **unstaged** with a `[Notice]`
  naming the other issue(s), matching what `plan_closeout` already does. Partial staging of
  "our hunks only" is rejected: the ledger records paths, not hunks, so it cannot be done
  reliably.
- **D2 (REQ-2), recommended:** in `along_commit.py`, run `sync_index_projections` also under
  `-n`. It is not a verification but a correctness transform (it only replaces projection blobs
  with ones compiled from the index). It still respects `ALONG_CLOSEOUT_DEFER_PROJECTIONS`.
  Effect: every `along commit -n` that stages `.along/` files also gets a synced board.
- **D3 (HISTORY), recommended:** stage an index blob built as "HEAD content of `HISTORY.md` +
  the lines this wrap added" instead of the working file; never rewrite the working file.

## Steps

### Step 1 - Shared-owner helper (closeout.py)
- Extract from `plan_closeout` a function:
  `foreign_owners(status: Dict[str, Any], keys: Sequence[str]) -> Dict[str, List[str]]`
  returning `{path_key(changed path): [other issue keys]}` for every changed file of `keys` that
  is also in the `changed_files` of an item whose key is not in `keys`.
- Rewrite `plan_closeout` to use it (behaviour unchanged: same `held` output). Existing tests in
  `tests/test_parallel_closeout.py` must pass untouched.

### Step 2 - Wrap holds back shared attributed files (lifecycle.py, REQ-3, D1)
- In `_auto_commit_wrapped_work` after `dirty_attributed` is computed: call
  `closeout.closeout_status(repo_root)`, then `closeout.foreign_owners(status, [issue key])`.
  The issue key is `f"{type}--{slug}"` from `issue` (fall back to `entities.find_issue_by_slug`).
  Wrap runs after the issue moved to `done/`; if the wrapped key is missing from
  `status["items"]`, build its own entry from `attributed_map` (the paths of `dirty_attributed`)
  so the comparison still works.
- Remove each shared path from `dirty_attributed` and print
  `[Notice] Left '<path>' out of the wrap commit: also attributed to <keys>. Commit it with: along commit -i <slug> --paths <path>`.
- Apply the same filter in `_warn_uncommitted_work` so its list and the `next:` hint match
  (REQ-4). Wrap any exception from `closeout_status` with a `[Warning]` and continue without the
  filter (fail-open, as other wrap auxiliaries do); do not swallow silently.

### Step 3 - PROTOCOL.md only when its source is not dirty (closeout.py + both callers, REQ-1)
- Add `closeout.protocol_reference_safe(repo_root: str, top: str, changes: Dict[str, str], commit_set: set) -> Tuple[bool, str]`:
  - source path = `<repo_root>/skills/along-init/protocol-reference.md`;
  - if that file is not tracked (`git ls-files --error-unmatch` fails) -> `(True, "")`
    (installed repos: the reference comes from the installed skills, nothing to check);
  - if it is in `changes` and its `path_key` is not in `commit_set` ->
    `(False, "its source skills/along-init/protocol-reference.md is uncommitted")`;
  - else `(True, "")`.
- In `_auto_commit_wrapped_work` (state_projections loop) and in `run_closeout`
  (`state_candidates`): when the candidate is `.along/PROTOCOL.md` (compare by `path_key`
  suffix `.along/protocol.md`), keep it only if the helper says safe; otherwise print
  `[Notice] Excluded '.along/PROTOCOL.md' from wrap commit: <reason>.` (same format as the KB
  exclusions).
- Leave `PROJECTION_FILES` and `WRAP_STATE_PROJECTION_FILES` unchanged.

### Step 4 - HISTORY.md: only this wrap's lines (lifecycle.py + closeout.py, D3)
- Add `closeout.stage_own_history(top: str, rel: str, own_marker: str) -> Optional[str]`:
  - read the HEAD blob (`git show HEAD:<rel>`; missing -> treat as empty) and the working file;
  - added lines = working lines not present in HEAD (line-set difference, keep working order);
  - own lines = added lines containing `own_marker` (the wrapped slug as written by
    `lifecycle.append_history`; check its format and use the exact token, for example the
    `[<slug>]` or `` `<slug>` `` form it writes);
  - if added == own -> return `rel` (stage normally, nothing foreign);
  - else build `HEAD text + own lines` (LF), write it with `git hash-object -w --path <rel> --stdin`
    and `git update-index --add --cacheinfo 100644,<sha>,<rel>` (same pattern as
    `gitgates.sync_index_projections`, reuse its CRLF handling) and return `None` so the caller
    does not pass the path to `--paths` (that would `git add` the whole working file over the blob);
    print `[Notice] Staged only this wrap's lines of '<rel>'; other sessions' lines stay unstaged.`
- Callers: `_auto_commit_wrapped_work` and `run_closeout` (marker: each wrapped slug; for
  closeout pass all keys of the run). On commit failure, `_auto_commit_wrapped_work` already
  runs `git reset HEAD -- <abs_paths>`: add the HISTORY path to that reset list.
- `--dry-run`: report the decision, stage nothing.

### Step 5 - Board sync under `-n` (along_commit.py, REQ-2, D2)
- Step 5a: change `if not parsed.skip_tests and not defer_projections:` to
  `if not defer_projections:`. Keep the rest. Update the comment to say why (not a check).

### Step 6 - Tests (hermetic, temp git repos)
In `tests/test_wrap_engine_writes.py` (reuse `_GitRepo`, `_we_write`, `_we_git`,
`_auto_commit_wrapped_work(..., dry_run=True)` for staging decisions, and a real run for
blob staging):
- `test_protocol_reference_stays_out_when_its_source_is_dirty`: commit
  `skills/along-init/protocol-reference.md` in setUp of this test, then modify it and
  `.along/PROTOCOL.md`; plan output has no `.along/PROTOCOL.md` and has the `[Notice]`.
- `test_protocol_reference_committed_when_source_clean`: modify only `.along/PROTOCOL.md` with a
  tracked clean source; it is committed (guards the `along update` case).
- `test_history_keeps_other_sessions_lines_unstaged`: HEAD has `HISTORY.md`; working copy
  appends one line with the wrapped slug and one with `other-slug`; after a real
  `_auto_commit_wrapped_work` (stub `along_commit.py` is not needed if the repo resolves the
  real script; otherwise check the index with `git show :.along/HISTORY.md`): the committed
  (or staged) blob has the own line and not the other one; the working file keeps both.
In `tests/test_parallel_closeout.py`:
- `test_wrap_leaves_file_shared_with_open_issue`: two in-progress issues whose ledgers both have
  an `edit` event for `src/shared.py` (use the existing ledger helpers in that file); dry-run
  wrap of the first prints the `[Notice]` and omits `src/shared.py`; `_warn_uncommitted_work`
  list omits it too.
- `test_foreign_owners_matches_plan_closeout_held`: helper output equals `held` paths.
- `test_protocol_reference_stays_out_of_closeout_projections` (closeout side of Step 3).
New test for D2 in the existing `along_commit` test module (find it with
`grep -rln "sync_index_projections\|Synced index projection" tests/`): `-n` commit of a staged
ticket with an untracked sibling ticket on disk -> board at HEAD has no row for the untracked one.
Do not edit existing tests.

### Step 7 - Doc
`docs/topic--session-lifecycle.md`, bullet **Atomic wrap auto-commit** (line ~124): add that
`.along/PROTOCOL.md` is left out while its tracked source is uncommitted, `HISTORY.md` is staged
with this wrap's lines only, files attributed to another open issue are left out with a notice
(as `along session close` already does), and the board is synced from the index even under
`--no-verify`. Bump `updated:`.

## Out of scope
- Hunk-level staging of shared files (D1).
- Untraced foreign edits in attributed files (no ledger names them): cannot be detected here.
- `docs/topic--cli-reference.md` wording, unless it states the old behaviour explicitly.

## Verification
1. `python .along/scripts/test.py -q tests/test_wrap_engine_writes.py tests/test_parallel_closeout.py tests/test_lifecycle_wrap.py`
   plus the `along_commit` test module from Step 6.
2. Full suite: `python .along/scripts/test.py -q`.
3. `along sanitize`; `along lint`.
4. Commit only this issue's files via `/along-commit` (the working tree holds other sessions'
   changes: do not stage them), then
   `along wrap wrap-commits-foreign-state-projections --summary "..." --no-decisions` and check
   with `git show --stat HEAD` that the wrap commit holds only this issue's files.
