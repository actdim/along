# Plan: Partition ISSUES/done/ by completion year and month

Execution Mode: Role-Based (`along-team`): ~30 engine modules build `done/` paths, plus a protocol
migration, docs, skills and an ADR; crosses entities, hooks, closeout, kb and migration subsystems.

## 1. Facts (read 2026-12-23..24)

- Layout: `.along/ISSUES/<key>.md` (68 active), `.along/ISSUES/done/<key>.md` (466) and
  `.along/ISSUES/done/<key>/` (162 plan folders). Closures per month: 2026-08 31, 09 126, 10 152,
  11 70, 12 97.
- `scripts/alongkit/entities/query.py:31` `scan_issues` parses every file; `find_issue` (line 78)
  calls it with `include_done=True` to find one slug.
- Modules matching `done` path construction (grep, 2026-12-24), by hit count: `migrate_protocol.py`,
  `commands/issue.py` (6), `orchestrator.py` (5), `session.py`, `lifecycle.py`,
  `entities/vocabulary.py`, `commands/session.py`, `closeout.py` (4), `runner/base.py`,
  `hooks/predicates.py`, `entities/query.py` (3), `entities/stubs.py`, `entities/projections.py`,
  `commands/lifecycle.py`, `along_wrap.py` (2), and 1 each in `acp_runner.py`, `repochecks.py`,
  `kb.py`, `handoff.py`, `entities/validation.py`, `entities/mutation.py`, `decisions.py`,
  `commands/doctor.py`, `acp/events.py`, `along_kb_sync.py`, `along_kb_search.py`, `along_init.py`,
  `along_history_sync.py`, `along_commit.py`.
- ~535 Markdown references to `ISSUES/done/` (most in `.along/ISSUES`, `.along/SESSIONS`,
  `.along/.migration-backup`; a few in ADRs and skills).
- Protocol: `docs/topic--domain-model.md:113-116` states closed issues move to
  `.along/ISSUES/done/<type>--<slug>.md`; line 365 states references are key-based and survive moves.
- Migration framework: `scripts/migrate_protocol.py` (versioned steps, backup to
  `.along/.migration-backup/`, `alongkit.migration.read_state`).
- Concurrent work: another session (`debt--unify-lifecycle-decisions`) currently edits
  `lifecycle.py`, `commands/lifecycle.py`, `commands/issue.py`, `hooks/predicates.py`,
  `repochecks.py`; `bug--stop-hook-uncommitted-false-positives` plans edits to `closeout.py` and
  `predicates.py`. Start only after those land, or in an `along worktree create` branch.

## 2. Design

### 2.1 One path authority

New module `alongkit/entities/archive.py` (the only place that knows the layout):

- `archive_dir(state_dir, completed) -> <state>/ISSUES/done/YYYY/MM`; `completed` is a date or
  `YYYY-MM-DD` string.
- `archived_path(state_dir, key, completed)` and `plan_dir_for(issue_path)`.
- `iter_archived(state_dir)` yields every closed issue file: `done/*/*/<key>.md` plus legacy
  `done/<key>.md`.
- `locate(state_dir, key) -> path | None`: `ISSUES/<key>.md`, then the cache entry for the key, then
  legacy `done/<key>.md`, then a bounded glob `done/*/*/<key>.md` (no front-matter parse).
- `move_to_archive(path, completed)` / `move_to_active(path)`: move the file and its plan folder
  together, `git mv` when tracked (existing helper if present, else plain rename), atomic per pair.

All modules in section 1 switch to these helpers; no module joins `"done"` by hand afterwards
(a test greps `scripts/` for `"done"` path joins outside `archive.py`).

### 2.2 Index cache (REQ-5)

`.along/.cache/issues-index.json` (untracked, added to the managed `.gitignore` block):
`{key: {path, mtime_ns, size, status, completed, milestone, refs...}}`. `scan_issues` reads it,
re-parses only files whose `(mtime_ns, size)` changed, drops vanished paths, rewrites atomically.
Corrupt or missing cache: full rebuild, never an error. Hook processes use the same cache.

### 2.3 Lifecycle (REQ-1)

`along issue done|cancel|supersede`, `along wrap` and closeout call `move_to_archive` with the
`completed` they set; `reopen` calls `move_to_active`. Existing reference rewrites stay key-based.

### 2.4 Migration (REQ-3, REQ-4)

New step in `migrate_protocol.py` for the new protocol version:

1. For each legacy `done/<key>.md`: read `completed`; missing or unparseable -> last commit date of
   the file (`git log -1 --format=%cs`), else mtime; record in the report.
2. Move file + plan folder via `archive.move_to_archive` (backup per the existing contract).
3. Rewrite relative Markdown links that pointed to a moved file or plan folder, in every `*.md` under
   the repo except `.along/.migration-backup/` and `node_modules/`; projections are recompiled, not
   rewritten.
4. Idempotent: nothing left in flat `done/` -> no-op. Dry-run prints the move list and link count.

### 2.5 Search scope (REQ-6)

`along_kb_search.py`: exclude `ISSUES/done/**` by default, `--include-done` to opt in.
`along init` / `along update` add `.along/ISSUES/done/` to the managed `.rgignore` and
`.code-review-graph-ignore` blocks (create-only lines, user content kept).

### 2.6 Protocol and docs (REQ-7)

- ADR: "Closed issues are archived by completion month; no numeric ids" (records both decisions of
  2026-12-24 and the rejected options: quarter level, `archive/` rename, numeric counter).
- `docs/topic--domain-model.md` (terminal states, milestone scan, reference resolution),
  `skills/along-init/protocol-reference.md` (source of `.along/PROTOCOL.md`), affected skills
  (`along-wrap`, `along-issue-sync`, `along-kb-search`, `along-team`, `along-init`).
- Protocol minor bump via `/along-version-bump` at release time, not in this issue's commits.

## 3. Steps (along-team step loop)

1. `along start done-archive-month-partition` after approval and the user's go-ahead, once the
   concurrent work in section 1 has landed (or in a worktree).
2. Tests first (red): archive helpers, mixed-layout lookup, parse-count on key lookup, lifecycle
   moves, migration fixture (moves, links, idempotence, missing `completed`), kb-search scope,
   no-hand-joined-`done` grep test.
3. `entities/archive.py` + index cache; switch `entities/*` and `query.py`.
4. Switch lifecycle, closeout, session, hooks, orchestrator/runner/acp, kb, history-sync, doctor,
   commit, init.
5. Migration step + dry-run on a copy of this repo; review the report.
6. Search-scope changes and managed ignore blocks.
7. ADR, docs, protocol reference, skills.
8. Run the migration on this repo (separate commit: moves + link rewrites only).
9. Verify (section 4), commit via `/along-commit`, wrap.

## 4. Verification

- `python .along/scripts/test.py` green; new tests red before their step and green after.
- Before/after timing of `along issue find <closed-slug>` and `along issue sync` on this repo, recorded
  in the session log.
- After migration: `along lint` clean (relative links), `along issue find` for 5 random closed keys,
  milestone progress unchanged (`along milestone sync` diff empty apart from paths), no file left in
  flat `done/`.
- `git log --follow` on a moved issue shows its pre-move history.

## 5. Risks

- Merge conflicts with in-flight branches that close issues into flat `done/`: readers accept the legacy
  layout (REQ-2) and the migration step can be re-run.
- Large rename commit: kept separate from logic commits so review and `git log --follow` stay clean.
- Cache staleness across worktrees: the cache lives per work tree under `.along/.cache/`, validated
  by mtime + size.
