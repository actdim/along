---
protocol: along
protocol_version: "4.9.1"
slug: done-archive-month-partition
type: debt
status: done
completed: 2026-12-24
priority: medium
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [entities, storage, migration]
blocked_by: []
related: [bug--stop-hook-uncommitted-false-positives]
plan_status: approved
---

# Partition ISSUES/done/ by completion year and month, with key-based lookup

`.along/ISSUES/done/` is flat and keeps growing: on 2026-12-23 it held 466 closed issues and 162 plan folders (3.8 MB), 31-152 closures per month (2026-08..12, ~95 on average). Every key lookup (`along issue find`, reference resolution, milestone sync, projections, closeout attribution) parses the front-matter of every file, so cost grows linearly with history, and agent searches (grep, kb-search, graph) are flooded by closed issues.

Decided with the user on 2026-12-24:
- Active issues stay flat in `ISSUES/` (`<key>.md` + `<key>/plan.md`), no hierarchy.
- On close (`done`, `superseded`, `cancelled`, `duplicate`) the issue file and its plan folder move to `ISSUES/done/YYYY/MM/`, by the `completed` date; `reopen` moves them back to `ISSUES/`.
- The archive folder keeps its name `done/` (no `archive/`); terminal status stays in the `status` field.
- No quarter level (a quarter is derived from the month in reports).
- No numeric issue ids: the slug key stays the only identity (a counter would collide across parallel sessions, worktrees and branches). An external tracker number, if ever synced, goes in its own field.
- Existing repositories are migrated by `migrate_protocol.py`.

## Requirements
- REQ-1: Closing an issue MUST place `<key>.md` and `<key>/` under `ISSUES/done/<YYYY>/<MM>/` derived from `completed`; `reopen` MUST move both back to `ISSUES/`.
- REQ-2: Every reader of closed issues (lookup, reference resolution, projections, milestone sync, closeout attribution, kb-search, history sync, doctor) MUST find issues in both the partitioned layout and a legacy flat `done/<key>.md`, and MUST resolve a key without parsing unrelated issue files when the path is computable.
- REQ-3: `migrate_protocol.py` MUST move existing flat `done/` entries into `done/YYYY/MM/` (with `git mv` when the repo is a Git work tree), back them up per the existing migration contract, rewrite relative Markdown links to moved files outside `.along/.migration-backup/`, and be idempotent.
- REQ-4: An entry without a parseable `completed` date MUST be placed by its last Git commit date (fallback: file mtime) and reported, never dropped.
- REQ-5: Full-history scans MUST use an untracked front-matter index cache invalidated per file (mtime + size), so repeated commands do not re-parse unchanged files.
- REQ-6: Default agent search scope (kb-search, code-review-graph ignore, `.rgignore`) MUST exclude `ISSUES/done/` unless explicitly requested.
- REQ-7: Protocol docs, the domain model and skills MUST describe the new layout; the change is recorded in an ADR and ships with a protocol minor version bump.

## Acceptance Criteria
- [x] `along issue done` / `cancel` / `supersede` place the file and plan folder in `done/YYYY/MM/`; `reopen` restores both (REQ-1).
- [x] `along issue find`, reference integrity, milestone sync and `ISSUES.md` work on a mixed tree (partitioned + legacy flat) (REQ-2).
- [x] Key lookup of a closed issue reads at most the target file plus the cache (test asserts parse count) (REQ-2, REQ-5).
- [x] Migration on a fixture repo: all entries moved, links rewritten, second run is a no-op, backup present (REQ-3).
- [x] Entry with missing `completed` is placed by commit date and listed in the migration report (REQ-4).
- [x] `/along-kb-search` without a flag returns no `ISSUES/done/` hits (REQ-6).
- [x] ADR recorded, `docs/topic--domain-model.md` and `.along/PROTOCOL.md` reference updated, protocol minor bump scheduled for the release (`/along-version-bump`, per the approved plan 2.6: not in this issue's commits) (REQ-7).
- [x] This repo migrated; `along lint` clean.
- [x] Automated tests passing
