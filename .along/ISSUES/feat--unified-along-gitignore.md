---
protocol: along
protocol_version: "4.9.1"
slug: unified-along-gitignore
type: feat
status: open
priority: medium
created: 2026-12-10
updated: 2026-12-10
agent: antigravity
tags: [git, init, migration, hygiene]
blocked_by: []
related: []
plan_status: approved
---

# Centralize .along/ ignore rules into managed .along/.gitignore

Ignore rules for ephemeral and machine-local artifacts under `.along/` are currently split inconsistently across three mechanisms:
1. Root `.gitignore` in `actdim-along` lists `.along/dashboard.html`, `.along/DASHBOARD.md`, `.along/.session/`, `.along/worktrees/`, `.along/.pending_worktrees.json`, `.along/diagnostics/`, `.along/.daemon/`, and `.along/artifacts/`, while `along init` does not scaffold or touch root `.gitignore` in consumer repositories.
2. Four subdirectories create their own local `.gitignore` files with inconsistent patterns (`diagnostics/.gitignore`, `.drafts/.gitignore`, and `.migration-backup/.gitignore` use `*`, while `artifacts/.gitignore` uses `*\n!.gitignore`, leaving `.along/artifacts/.gitignore` untracked in consumer repos without root `.gitignore` overrides).
3. `worktree.py:_ensure_git_exclude()` writes `.along/worktrees/`, `.along/.pending_worktrees.json`, `.along/.session/`, and `.along-worktree.json` into `.git/info/exclude` locally only when a worktree is created.
4. `along init` leaves `.session/`, `.daemon/`, `worktrees/`, `.pending_worktrees.json`, `dashboard.html`, and `DASHBOARD.md` completely unignored in new consumer repositories.

Consolidate all `.along/`-scoped ignore rules into a single tracked `.along/.gitignore` managed by `along init`, `along migrate`, and runtime directory helpers, eliminate per-subdirectory `.gitignore` files, keep `.along-worktree.json` in `.git/info/exclude`, clean `actdim-along`'s own root `.gitignore`, and warn on duplicate `.along/` rules in consumer root `.gitignore` files without editing them.

## Requirements
- REQ-1: `alongkit.scaffold` MUST define a canonical managed `.along/.gitignore` block (`# BEGIN ALONG-GITIGNORE` ... `# END ALONG-GITIGNORE`) covering `/.session/`, `/diagnostics/`, `/artifacts/`, `/.daemon/`, `/.drafts/`, `/.migration-backup/`, `/worktrees/`, `/.pending_worktrees.json`, `/dashboard.html`, and `/DASHBOARD.md`, while preserving user-authored lines outside the managed block.
- REQ-2: `along init` (`scripts/along_init.py`) MUST create or update `.along/.gitignore` (including in nested `.along/` contexts) and MUST NOT create per-subdirectory `.gitignore` files under `diagnostics/` or `artifacts/`.
- REQ-3: Standalone runtime directory helpers (`repo.ensure_diagnostics_dir`, `webdev.evidence.ensure_artifacts_dir`, `drafts.drafts_dir`, `migration.backup_root`) MUST NOT create per-subdirectory `.gitignore` files, and when operating on an installed `.along/` state directory MUST ensure `.along/.gitignore` contains the managed block (never creating `.along/` when not installed).
- REQ-4: `worktree._ensure_git_exclude()` MUST keep `.along-worktree.json` in `.git/info/exclude` (as it lives at the worktree root outside `.along/`) and stop duplicating `.along/`-internal paths there.
- REQ-5: `migrate_protocol.py` MUST add an idempotent migration step and standalone heal pass that: (a) creates or updates `.along/.gitignore`, (b) removes legacy untracked Along-generated subdirectory `.gitignore` files (`diagnostics/.gitignore`, `artifacts/.gitignore`, `.drafts/.gitignore`, `.migration-backup/.gitignore` when matching Along defaults), and (c) detects and prints a `[WARN]` for duplicate `.along/` ignore patterns in the repository's root `.gitignore` without modifying user-owned root `.gitignore` files.
- REQ-6: `along doctor` MUST report missing/stale `.along/.gitignore`, lingering legacy subdirectory `.gitignore` files, and duplicate `.along/` patterns in root `.gitignore`.
- REQ-7: The `actdim-along` repository MUST commit `.along/.gitignore` and remove the migrated `.along/...` ignore lines from its own root `.gitignore`.
- REQ-8: Documentation, ADR, `repochecks.check_untracked_exports` diagnostics, and automated tests MUST be updated to reflect the unified `.along/.gitignore` contract.

## Acceptance Criteria
- [ ] `along init` and `along migrate --apply` create/update a tracked `.along/.gitignore` with a managed block and preserve custom lines outside it.
- [ ] No per-subdirectory `.gitignore` files are created in `diagnostics/`, `artifacts/`, `.drafts/`, or `.migration-backup/`.
- [ ] Legacy untracked subdirectory `.gitignore` files are cleaned up on migration, and duplicate `.along/` rules in consumer root `.gitignore` produce a clear warning without mutating root `.gitignore`.
- [ ] `actdim-along` root `.gitignore` no longer carries `.along/...` rules and `.along/.gitignore` is tracked.
- [ ] All unit/integration tests, `along sanitize`, `along lint`, and KB link checks pass.
