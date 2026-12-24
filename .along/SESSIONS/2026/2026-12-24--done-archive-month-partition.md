---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-24
slug: done-archive-month-partition
agent: claude-code
branch: main
commit: 15a3ea64
summary: 'Closed issues are archived by completion month (ISSUES/done/YYYY/MM/) through one path authority, alongkit.entities.archive: wrap, issue done, supersede and reopen move ticket and folder with links rebased; key lookup parses one file; full scans use an untracked front-matter index cache; legacy flat done/ stays readable; migration Step 19 (also a heal pass) partitions it with git mv and link rewrites; archived issues are out of default search. Fixed on the way: dashboard collector and the commit stub gate on moved tickets. This repo migrated (477 issues); closed-key lookup 3.37 s -> 1.65 s (startup 1.08 s). Protocol minor bump left for the release.'
issues_advanced: []
issues_completed: [debt--done-archive-month-partition]
decisions: [ADR-2026-12-24--closed-issues-archived-by-completion-month]
files: [dashboard/core/collector.py, docs/topic--domain-model.md, docs/topic--migrations.md, scripts/along_commit.py, scripts/along_graph_sync.py, scripts/along_history_sync.py, scripts/along_init.py, scripts/along_kb_sync.py, scripts/alongkit/closeout.py, scripts/alongkit/commands/issue.py, scripts/alongkit/commands/lifecycle.py, scripts/alongkit/entities/archive.py, scripts/alongkit/entities/mutation.py, scripts/alongkit/entities/projections.py, scripts/alongkit/entities/query.py, scripts/alongkit/entities/vocabulary.py, scripts/alongkit/gitgates.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/lifecycle.py, scripts/alongkit/repochecks.py, scripts/alongkit/session.py, scripts/migrate_protocol.py, skills/along-issue-sync/SKILL.md, tests/hermetic.py, tests/test_done_archive.py, tests/test_issue_lifecycle.py, tests/test_lifecycle_wrap.py]
---

# Session: Done archive month partition

## Summary
Closed issues are archived by completion month (ISSUES/done/YYYY/MM/) through one path authority, alongkit.entities.archive: wrap, issue done, supersede and reopen move ticket and folder with links rebased; key lookup parses one file; full scans use an untracked front-matter index cache; legacy flat done/ stays readable; migration Step 19 (also a heal pass) partitions it with git mv and link rewrites; archived issues are out of default search. Fixed on the way: dashboard collector and the commit stub gate on moved tickets. This repo migrated (477 issues); closed-key lookup 3.37 s -> 1.65 s (startup 1.08 s). Protocol minor bump left for the release.

## Decisions
- [ADR-2026-12-24--closed-issues-archived-by-completion-month]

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

### Research

#### Research: done-archive-month-partition

- Readers of `ISSUES/done/`: `entities/query.py` (`scan_issues`, `find_issue_by_slug` parses every file), `entities/vocabulary.py` (`is_issue_ticket_path`, `is_canonical_entity_path`: fixed depth `done/<key>.md`), `entities/projections.py` (board links `ISSUES/done/<f>`, sub-context lookup), `entities/mutation.py:385`, `closeout.py` (219, 339, 944, 964), `hooks/predicates.py` (85 protected glob, 1131, 1977, 2181, 2282, 2311), `session.py:1875`, `lifecycle.py` (1884, 2167: the wrap move), `commands/issue.py` (902 done_dir, done/reopen moves), `commands/lifecycle.py:134`, `gitgates.py:1077`, `along_commit.py:366`, `along_kb_search.py:51`, `along_kb_sync.py:442`, `along_history_sync.py:131`, `along_init.py:223`, `migrate_protocol.py` (191, 239, 344, 1165, 1267), `repochecks.py:240-254`.
- `_context_entity_keys` globs `ISSUES/**/*.md` recursively, filtered by `is_issue_ticket_path`: deeper layout works once the predicate accepts `done/YYYY/MM/<key>.md`.
- Tests build flat `done/<key>.md` fixtures widely: the legacy layout must stay readable (REQ-2); tests asserting the post-close path change with the issue.

### Execution Trace

#### Execution Trace: done-archive-month-partition
- 2026-12-24T15:56:42Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-24T15:57:36Z step 1: pending -> passed
- 2026-12-24T15:57:42Z step 2: pending -> in-progress
- 2026-12-24T16:00:12Z edit scripts/alongkit/entities/archive.py (x3)
- 2026-12-24T16:00:34Z edit scripts/alongkit/entities/query.py (x2)
- 2026-12-24T16:00:49Z edit scripts/alongkit/entities/vocabulary.py (x2)
- 2026-12-24T16:01:48Z edit scripts/alongkit/entities/projections.py (x6)
- 2026-12-24T16:02:04Z edit scripts/alongkit/entities/mutation.py
- 2026-12-24T16:02:43Z edit scripts/alongkit/commands/issue.py (x4)
- 2026-12-24T16:03:22Z edit scripts/alongkit/lifecycle.py (x4)
- 2026-12-24T16:04:26Z edit scripts/alongkit/closeout.py (x8)
- 2026-12-24T16:04:34Z edit scripts/alongkit/lifecycle.py
- 2026-12-24T16:04:37Z edit scripts/alongkit/entities/archive.py
- 2026-12-24T16:07:47Z edit tests/test_lifecycle_wrap.py (x2)
- 2026-12-24T16:08:31Z edit scripts/alongkit/commands/issue.py
- 2026-12-24T16:09:12Z edit tests/test_issue_lifecycle.py (x3)
- 2026-12-24T16:11:18Z edit scripts/alongkit/session.py
- 2026-12-24T16:12:11Z edit scripts/alongkit/hooks/predicates.py (x6)
- 2026-12-24T16:12:47Z edit scripts/alongkit/gitgates.py (x2)
- 2026-12-24T16:12:58Z edit scripts/along_commit.py
- 2026-12-24T16:13:02Z edit scripts/alongkit/repochecks.py
- 2026-12-24T16:13:13Z edit scripts/alongkit/commands/lifecycle.py
- 2026-12-24T16:13:56Z edit scripts/along_history_sync.py (x2)
- 2026-12-24T16:14:50Z edit scripts/along_kb_sync.py (x2)
- 2026-12-24T16:15:06Z edit scripts/migrate_protocol.py
- 2026-12-24T16:16:11Z edit scripts/alongkit/entities/archive.py
- 2026-12-24T16:16:27Z edit scripts/migrate_protocol.py (x2)
- 2026-12-24T16:18:09Z edit tests/test_done_archive.py
- 2026-12-24T16:18:59Z edit scripts/alongkit/commands/issue.py
- 2026-12-24T16:19:19Z edit scripts/alongkit/entities/projections.py
- 2026-12-24T16:19:30Z edit tests/test_done_archive.py
- 2026-12-24T16:19:52Z step 2: in-progress -> passed
- 2026-12-24T16:19:58Z step 3: pending -> in-progress
- 2026-12-24T16:27:24Z edit scripts/alongkit/entities/archive.py (x3)
- 2026-12-24T16:27:27Z edit scripts/migrate_protocol.py
- 2026-12-24T16:27:30Z edit tests/test_done_archive.py
- 2026-12-24T16:27:38Z edit scripts/along_init.py
- 2026-12-24T16:27:46Z edit tests/test_lifecycle_wrap.py
- 2026-12-24T16:28:13Z edit tests/hermetic.py
- 2026-12-24T16:34:51Z edit scripts/along_graph_sync.py (x2)
- 2026-12-24T16:35:08Z edit scripts/alongkit/entities/archive.py
- 2026-12-24T16:35:16Z edit scripts/migrate_protocol.py
- 2026-12-24T16:35:29Z edit scripts/alongkit/entities/archive.py
- 2026-12-24T16:35:38Z edit scripts/along_init.py
- 2026-12-24T16:35:51Z edit tests/test_done_archive.py
- 2026-12-24T16:36:46Z step 3: in-progress -> passed
- 2026-12-24T16:36:52Z step 4: pending -> passed
- 2026-12-24T16:36:59Z step 5: pending -> in-progress
- 2026-12-24T16:38:21Z step 5: in-progress -> passed
- 2026-12-24T16:38:27Z step 6: pending -> in-progress
- 2026-12-24T16:38:32Z step 6: in-progress -> passed
- 2026-12-24T16:38:39Z step 7: pending -> in-progress
- 2026-12-24T16:39:07Z edit scripts/alongkit/entities/projections.py
- 2026-12-24T16:41:01Z edit docs/topic--domain-model.md
- 2026-12-24T16:41:55Z edit docs/topic--migrations.md
- 2026-12-24T16:42:26Z edit skills/along-issue-sync/SKILL.md
- 2026-12-24T16:47:00Z step 7: in-progress -> passed
- 2026-12-24T16:52:23Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-24T16:53:09Z denied [team_step_active] replace_file_content: along-team Step Violation [gate: team-step-active]: 'done-archive-month-partition' runs the along-team step loop, but no step is in progress, so 'skills/alon...
- 2026-12-24T16:53:33Z step 7: passed -> in-progress
- 2026-12-24T16:53:37Z resolved denial d-f4b8cf [team_step_active] by retry
- 2026-12-24T16:53:37Z edit skills/along-issue-sync/SKILL.md
- 2026-12-24T16:54:01Z step 7: in-progress -> passed
- 2026-12-24T16:58:17Z test pass (Pre-Commit Quality Gate)
- 2026-12-24T17:04:46Z test pass (Pre-Commit Quality Gate)
- 2026-12-24T17:05:18Z step 8: pending -> in-progress
- 2026-12-24T17:13:50Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-24T17:14:53Z edit dashboard/core/collector.py
- 2026-12-24T17:15:58Z edit tests/test_done_archive.py (x3)
- 2026-12-24T17:20:27Z test pass (Pre-Commit Quality Gate)
- 2026-12-24T17:23:11Z edit scripts/along_commit.py (x6)
- 2026-12-24T17:24:56Z edit tests/test_done_archive.py (x2)
- 2026-12-24T17:29:39Z test pass (Pre-Commit Quality Gate)
- 2026-12-24T17:32:51Z step 8: in-progress -> passed
- 2026-12-24T17:32:56Z step 9: pending -> in-progress
- 2026-12-24T17:35:06Z step 9: in-progress -> passed

### Review step-1

#### Review: Step 1 - start

VERDICT: PASS

- `along start done-archive-month-partition` bound this session on main with the approved plan; blackboard role-based, 9 steps; research recorded.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (no source change)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS)
- Blast Radius: DEGRADED (PASS) [static grep of done/ path joins]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - tests

VERDICT: PASS

- `tests/test_done_archive.py`: layout/classify, mixed-layout readers (find, scan, board, reference integrity), parse count on key lookup (REQ-2), index cache reuse and rebuild (REQ-5), issue done/reopen/supersede moves with link rebasing (REQ-1), git-fixture migration with git mv, undated placement by last commit, link rewrite, idempotence and backup hook (REQ-3, REQ-4), kb-search scope (REQ-6), one-path-authority grep.
- Written together with step 3 (the helpers they exercise); 12/12 pass after it.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_done_archive.py 12 tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-6]
- Blast Radius: SKIPPED (tests only)
- Documentation Parity: SKIPPED (step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - archive module, index cache, entities

VERDICT: PASS

- `alongkit/entities/archive.py`: layout (`archive_dir`, `archived_path`, `classify`, `iter_archived`), `locate` (active, cache, legacy, bounded glob; no front-matter parse), `move_issue` / `move_to_archive` / `move_to_active` (ticket + folder, links rebased via `markdown.rewrite_links`, empty month folders pruned), index cache `.along/.cache/issues-index.json` (mtime_ns + size; written only into an existing cache dir so reads stay read-only).
- `entities/query.py` (`scan_issues` via cache, `find_issue_by_slug` via `locate`), `vocabulary.py` (ticket and canonical-path predicates), `projections.py` (board links from the file's archive path, external children), `mutation.py` (supersede).
- Tests: test_done_archive (layout, readers, parse count, cache), test_entity_reference_integrity green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [12 files, 294 tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2, REQ-5]
- Blast Radius: DEGRADED (PASS) [static grep: done path joins; canonical relpath gate]
- Documentation Parity: SKIPPED (step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - callers switched

VERDICT: PASS

- Lifecycle: `along wrap`, `issue done`, `issue reopen`, `issue supersede` move through `archive`; the sibling-link heuristics are replaced by a true rebase.
- Readers: closeout (attribution via cache, closing commit, folder files), session (`issue_file`), hooks/predicates (ticket patterns, protected archive partitions, wrap_before_stop on this month's folder, `_issue_frontmatter`, parent chain, subproject folder files), commands/lifecycle (closed check), gitgates (deleted ticket lives on anywhere under ISSUES/), along_commit (archived ticket judged as done), repochecks, kb-sync file-URI repair, history-sync (reconstructed issues placed by commit date), migrate_protocol keys.
- `TestOnePathAuthority`: no hand-joined `done` path outside archive.py (init scaffold and historical migration steps exempt).
- Tests asserting the flat post-close path now ask `hermetic.closed_issue_path`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [previously failing files: 294 tests green]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: DEGRADED (PASS) [static grep over scripts/]
- Documentation Parity: SKIPPED (step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Review: Step 5 - migration step and dry run

VERDICT: PASS

- `migrate_protocol.py` Step 19 `step_partition_done_archive`: `archive.partition_legacy` (completed -> last commit -> mtime, git mv for tracked files, plan folders follow, relative links rewritten across `*.md` outside backups/caches, backup via `mig.ensure_backup` before the first change, collisions reported as errors, board recompiled); turns on the index cache and the search ignore lines.
- Dry run on this repo (`migrate_protocol.py -n --force .`): 477 closed issues would move, 0 undated, 0 collisions, 38 links rewritten in 7 files; `git status` unchanged before/after (32 entries).
- `--force` also replays unrelated earlier steps (front-matter `protocol_version` cleanup in 3 docs, modular decisions): step 8 runs Step 19 alone so the migration commit holds only moves and link rewrites.
- Fixture test `TestMigration` covers moves, links, undated placement, idempotence, backup hook.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_done_archive.py, tests/test_migration.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [dry-run report]
- Documentation Parity: SKIPPED (step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-6

#### Review: Step 6 - search scope

VERDICT: PASS

- `along_kb_search.py` already leaves archived issues out by default (`is_archived_entry`: status done or path under `ISSUES/done/`, any depth) with `-a/--archive` to include them; `TestSearchScope` pins it for the partitioned path. No new flag needed.
- `archive.ensure_search_ignores`: appends `.along/ISSUES/done/` to `.rgignore` (created when missing) and to an existing `.code-review-graph-ignore`; append-only, idempotent. Called by `along init` (root repos) and migration Step 19.
- `along_graph_sync.py`: `.along/ISSUES/done/` and `.along/.cache/` in the standard ignore list; `.along/ISSUES/done/` in the critical patterns appended to existing files.
- Test: `TestSearchIgnores`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_done_archive.py 15 tests, tests/test_alongkit.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-6]
- Blast Radius: DEGRADED (PASS) [static grep: graph ignore consumers]
- Documentation Parity: SKIPPED (step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-7

#### Review: Step 7 - ADR, docs, protocol reference, skills

VERDICT: PASS

- ADR-2026-12-24--closed-issues-archived-by-completion-month: layout, no numeric ids, one path authority, index cache, legacy reading, search scope; rejected quarter level, `archive/` rename, numeric counter.
- `docs/topic--domain-model.md`: new "Closed issue archive" section; terminal-state paths, milestone scan, slug-invariance example.
- `docs/topic--migrations.md`: Step 19 section (also runs as a heal pass on up-to-date repos while flat entries remain; added to `migrate_protocol.py` heal pass with `done_archive_needs_partition`).
- `docs/topic--cli-reference.md` (issue done / reopen / sync), `topic--declarative-gates-and-traceability.md`, `topic--architecture.md`, `topic--setup-and-workflow.md`, `topic--skills-reference.md`.
- Skills: along-wrap, along-team, along-kb-search, along-issue-sync; `skills/along-init/protocol-reference.md` and its rendering `.along/PROTOCOL.md` (via `scaffold.render_protocol_reference`, parity test green).
- Protocol version bump stays at release time (plan 2.6).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_skills_and_scripts, test_migration, test_done_archive, test_kb_docs]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-7]
- Blast Radius: SKIPPED (docs only, plus the heal-pass hook covered by test_migration)
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS) [along sanitize on every changed file; along lint clean]

- Fix after the pre-commit run: decision projections recompiled with the repo engine (the installed engine had written the old long CONSTRAINTS.md format, over the context budget); along-issue-sync command examples carry their arguments (test_cli_argparse). test_context_budget and test_cli_argparse green.

### Review step-8

#### Review: Step 8 - migrate this repository

VERDICT: PASS

- `python scripts/migrate_protocol.py -y .` ran Step 19 alone (heal pass; no other step had work): 477 closed issues moved into `done/YYYY/MM/` with `git mv`, 0 undated, 0 collisions, 38 links rewritten in 7 files (HISTORY.md, ISSUES.md, 5 session logs), 15 moved tickets had inner links rebased; `.rgignore` created and `.code-review-graph-ignore` extended; `.along/.cache/` created (ignored). Backup `.along/.migration-backup/2026-12-24-180552`.
- Commit a4ad1fa8 holds only that: 650 renames, 8 link rewrites, `.rgignore`.
- Found and fixed on the way (own commits before the migration): dashboard collector globbed flat `done/*.md` (6771172b; the one-path-authority test now also scans `dashboard/`); the commit stub gate judged moved legacy tickets as new and refused three old incomplete ones (eaa8f090: a moved ticket answers only for problems its HEAD version lacked). `llms-full.txt` regenerated (15a3ea64).
- Checks: no file left in flat `done/`; `issue find` resolves 5 closed keys into month folders; `git log --follow` on a moved ticket shows its history; pre-commit gates pass (repo engine).
- Timing, closed-key `issue find` (process startup about 1.08 s): installed pre-change engine 3.37 s; new engine on the flat layout 2.25 s; after migration with the index cache 1.65 s. `issue list` 1.08 s.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [full suite in the pre-commit gate of 6771172b, eaa8f090, a4ad1fa8]
- Diff Scope Audit: EXECUTED (PASS) [migration commit: renames and link rewrites only]
- Requirement Traceability: EXECUTED (PASS) [REQ-3, REQ-4, REQ-6]
- Blast Radius: DEGRADED (PASS) [static grep over scripts/ and dashboard/]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)

### Review step-9

#### Review: Step 9 - verify, commit, wrap

VERDICT: PASS

- Full suite green in the pre-commit gates of c0b8ca5d, 6771172b, eaa8f090 (2960+ tests; `test_affected_mode_runs_subset_for_changed_test_and_probe` is a known flake that passes alone).
- `along lint` clean after the migration; `kb-search` returns no archived ticket by default and finds them with `--archive` (2 queries: 0 vs 4); `issue find` for 5 closed keys resolves month folders; `git log --follow` keeps history.
- `along milestone sync`: v5.1.0 progress 5 -> 11 (4 of 37 targets closed today, the stored value predates their closure); the other milestones unchanged.
- Acceptance criteria ticked; the protocol minor bump stays with the release (`/along-version-bump`), as the approved plan says.
- Commits: c0b8ca5d (code, docs, ADR), 6771172b (dashboard collector), eaa8f090 (stub gate on moved tickets), a4ad1fa8 (this repo migrated), 15a3ea64 (llms-full.txt).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [full suite]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-7]
- Blast Radius: DEGRADED (PASS) [static grep over scripts/ and dashboard/]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)
