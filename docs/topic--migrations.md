---
protocol: along
slug: migrations
title: Protocol & Repository Migrations Guide
type: guide
created: 2026-08-30
updated: 2026-11-25
tags: [migrations, upgrade, protocol, changelog, versioning, data-safety]
sources:
  - path: scripts/migrate_protocol.py
    hash: "e753dc917f3512bf3e8eb0dc7aed44d5a0d9c744279de0c5428b77cc593aa80e"
---

# Protocol & Repository Migrations Guide

This guide documents the versioned migration pipeline for the `ALONG-PROTOCOL` (`.along/`).

---

## 1. Overview & Execution Engine

The migration engine (`scripts/migrate_protocol.py`) inspects the target repository's
current structure and executes sequential migration steps to bring it up to the latest
standard. It is invoked by `/along-init` and `/along-update`, and by hand:

```bash
python scripts/migrate_protocol.py <target_root> --dry-run   # print the plan, write nothing
python scripts/migrate_protocol.py <target_root> --apply     # perform it
python scripts/migrate_protocol.py <target_root> --apply --force   # ignore the recorded state
```

Installing does not migrate. `install.ps1` / `install.sh` print how to run the engine and
do nothing to the repository unless given `-Migrate` / `--migrate`.

```mermaid
flowchart TD
    A["Legacy Repo (v1.0)"] -->|Step 1: Tasks to Issues| B["v1.1.0 (ISSUES structure)"]
    B -->|Step 2: Scaffolding KB & Graph| C["v1.3.0 (Knowledge Base & Graph)"]
    C -->|Step 3: Entity Ecosystem| D["v1.5.0 (Milestones, Done Issues, Sessions)"]
    D -->|Step 4: Along Directory| E["v2.0.0 (Along Ecosystem & protocol: along)"]
    E -->|Step 7: LLM-Wiki & docs/| F["v2.1.0 (docs/ KB, In-Place Provenance, Domain-First Skills)"]
    F -->|Step 10: Version SSOT Cleanup| G["v3.0.0 (Version SSOT & KB Schema Decoupling)"]
```

---

## 2. What the Engine Is Allowed To Do

The engine used to move legacy content by deleting whatever occupied the destination
(`os.remove(dst)` followed by `shutil.move`). A repository holding both a legacy
`.agents/` and an already-started `.along/` - a partial migration, or two branches
migrating separately - therefore lost the newer `DECISIONS.md` and `HISTORY.md`, which
are append-only by protocol and so irrecoverable. Five rules now hold, each with a
behavioral test in `tests/test_migration.py`:

1. **A destination file is never deleted.** What happens on a collision depends on the
   file class, and every outcome keeps both bodies:

   | Destination | Policy | Result |
   | :--- | :--- | :--- |
   | `DECISIONS.md`, `HISTORY.md` | Union merge | Entries the legacy copy has and the destination lacks are appended, deduplicated. This is what `.gitattributes` already does across branches (`merge=union`). |
   | `ISSUES.md`, `INDEX.md`, `DASHBOARD.md`, `dashboard.html` | Keep destination | Derived projections carry nothing their sources do not. The legacy copy is dropped; recompile with `/along-issue-sync` or `/along-kb-sync`. |
   | Entity files, anything else | Keep destination | The legacy copy is preserved as `<name>.legacy.md` beside it and reported as a resolved collision. |

2. **Dry run is the default for anything but a human at a terminal.** A caller that is
   not attached to a TTY gets the plan and a notice; mutation requires `--apply`. The two
   ways this engine used to run - from the installer and from the test suite - were both
   invocations nobody had asked for.
3. **A backup precedes the first change.** `.along/` and `.agents/` are copied to
   `.along/.migration-backup/<timestamp>/` before anything is modified, and the path is
   printed. The backup directory ignores itself via its own `.gitignore`, so it never
   reaches history and never edits the user's. Machine-local state (`diagnostics/`,
   `.session/`, `artifacts/`, `worktrees/`) is not copied, and only the newest 5 snapshots
   are kept (`migration.BACKUP_SKIP`, `migration.BACKUP_KEEP`). Rule-pack backups
   (`along rules restore`, `rules attach` on conflict) land in the same self-ignoring directory.
4. **Undecodable files are skipped and reported.** Markdown was read with
   `errors="ignore"` and written back, which deleted every byte that was not valid UTF-8.
   Reads are strict; a file that fails to decode is listed in the report and left alone.
   The same holds for a file that cannot be opened at all (a path over the platform's
   length limit, a lock): it is listed as skipped and the run goes on.
5. **A migration stays inside its own state.** Steps that need "every file of the state"
   or "every `AGENTS.md` of the repository" get them from two scans in
   `scripts/alongkit/migration.py` (`state_files`, `context_files`) and never walk a folder
   themselves; a structural test enforces it. The scans do not enter:
   - the machine-local entries at the top of `.along/` (`worktrees/`, `.session/`,
     `diagnostics/`, `artifacts/`, `scripts/`, `.drafts/`, the backup folder). A worktree
     under `.along/worktrees/` is a whole checkout of another branch, with its own state
     and packages;
   - `node_modules`, `.git`, `.venv`, `venv`, `__pycache__`, `.pnpm-store`, `.tox` at any
     depth;
   - any folder with its own `.git`: a nested repository, a submodule, a worktree.

   A legacy `.agents/` makes the version chain run only while it holds something Along
   would move (`ISSUES`, `DECISIONS.md`, ...). `.agents/` is also another tools' convention;
   a folder with only their files is left alone and is no reason to migrate again.

`.along/.protocol-version` records the version the repository was last migrated to, so a
second run reports `already at v<version>; nothing to do` instead of re-executing eight
steps whose idempotency held only by accident. `--force` overrides it.

`.along/.layout-revision` (tracked) records the number of the latest migration step that
was applied (`migration.MIGRATION_REVISION`, the step numbers of section 3). A completed
migration writes it, a repository already at the current version gets it on the next run,
and `along version-bump --protocol` writes it with the release. A step that changes the
layout without a protocol version change raises the number. An engine that meets a higher
number than its own refuses to change the repository
(see [One Installed Engine](./topic--setup-and-workflow.md#one-installed-engine)), and the
engine refuses to migrate a repository that is newer than itself.

Every operation is recorded, so both modes end with the same report: the operations
grouped by kind, the collisions and how each was resolved, the skipped files, and the
backup path. All of it is implemented once, in `scripts/alongkit/migration.py`; a test
fails if the engine calls `shutil.move`, `os.remove` or their neighbours directly.

---

## 3. Version Migration Steps

### `v1.0.0` -> `v1.1.0`: Tasks to Issues
- Renames `TASKS.md` -> `ISSUES.md` and `TASKS/` -> `ISSUES/`.
- Enforces kebab-case `<type>--<slug>.md` naming for all issue files.

### `v1.1.0` -> `v1.3.0`: Knowledge Base & Code Graph
- Scaffolds initial Knowledge Base (`INDEX.md`, `topic--architecture.md`, `topic--domain-model.md`, `topic--setup-and-workflow.md`).
- Creates `.code-review-graph-ignore` with standard excludes (`node_modules/`, `dist/`, `build/`, `SESSIONS/`).

### `v1.3.0` -> `v1.5.0`: Entity Ecosystem & Retro-Synthesis
- Scaffolds `.along/MILESTONES/`, `.along/ISSUES/done/` and `.along/SESSIONS/<YYYY>/` (risk, spike and checklist folders are no longer created; see Step 16).
- Retroactively synthesizes completed milestones from Git history and session logs.
- Sanitizes non-ASCII typography (replacing em-dashes with standard ASCII hyphens).

### `v1.5.0` -> `v2.0.0`: Along Rebranding & Isolated `.along/`
- Migrates `.agents/` to `.along/` and updates `protocol: along` YAML front-matter across all entities.
- Validates entity relationships (`blocked_by`, `related`, `parent`) and verifies zero DAG cycles.

### `v2.0.0` -> `v2.1.0`: LLM-Wiki Architecture & Singular Domain-First Skills
- Migrates active Knowledge Base articles from `.along/KB/` to top-level `docs/`.
- Preserves raw, unmanaged source notes in-place with SHA-256 provenance tracking.
- Standardizes all 3-part skills to Singular Domain-First format (`along-<entity>-<action>`).
- Enforces mandatory `along-kb-search` agent querying rule to minimize token usage.

### `v2.2.27` -> `v3.0.0`: Version SSOT Cleanup & KB Schema Decoupling (Step 10)
- Strips legacy hardcoded `protocol_version` declarations from `docs/*.md` (`topic--*.md` and `INDEX.md`) front-matter while preserving mandatory `protocol: along` marker.
- Strips ` [vX.Y.Z]` title suffixes from local `skills/*/SKILL.md` manifests.
- Decouples documentation sync from version bump churn, preventing spurious diffs and hash invalidation across releases.

### `v4.4.3` -> `v4.4.4`: One VISION per Context (Step 13)
- A folder's own root `VISION.md` is reconciled into `.along/VISION.md` and deleted (copy kept in `.along/.migration-backup/<timestamp>/root/`):
  - `.along/VISION.md` missing or an empty skeleton (only headings, italic lines, comments) -> content moved;
  - same content -> root copy removed;
  - both with content -> root content appended inside `<!-- along:imported-vision needs-restructure ... -->` ... `<!-- /along:imported-vision -->`, which the agent decomposes (scope / non-goals / roadmap stay; architecture -> `docs/topic--architecture.md`; backlog -> issues and milestones) and `along doctor` reports until it is gone.
- Links to the root file are repointed: from `README.md` and `docs/` to `docs/INDEX.md` (stable entry point), from `.along/` files to `.along/VISION.md`. Relative links inside the moved text are rebased.
- Root notes (`ROADMAP.md`, `ARCHITECTURE.md`, `SPEC.md`, `TODO.md`, `DESIGN.md`) are listed as agent actions, never moved.
- Runs as a standalone pass on a repository already at the current version, so a root `VISION.md` added later is still healed without re-running the version chain.
- `VISION.md` files in subfolders are never touched: they belong to their subproject.

### `v4.4.5`: Per-Machine Diagnostics Leave the Index (Step 14)
- Files under any `.along/diagnostics/` (hook audit, activity traces, heartbeat, a leftover `circuit_breaker.json` from before the breaker was removed) that were committed before the directory ignored itself are removed from the git index with `git rm --cached`; the files stay on disk and the removal is staged for the next commit.
- Runs on every migration, including an up-to-date repository; a second run finds nothing, outside git it does nothing, `--dry-run` only lists the paths.
- From then on the `untracked_exports` gate rejects staging them again, and `along doctor` reports any that remain.

### `v4.5.1`: Retired Gate Artifacts (Step 15)
- The circuit breaker and the tool-nature classifier were removed in `debt--gate-simplification`; nothing reads what they left. `.along/diagnostics/circuit_breaker.json`, `.along/diagnostics/syntax_churn.json` and `.along/tool_rules.yaml` are deleted after a backup to `.along/.migration-backup/`.
- A top-level `tools:` section in `.along/rules/gates.yaml` is ignored by the gate loader. Since the file is repository-owned, the step only reports it (`[WARN]`, recorded as `review`); remove it by hand.
- The live activity traces (`.along/diagnostics/activity_trace.json`, `.along/diagnostics/activity/`) stay.
- Runs on every migration, including an up-to-date repository (as a heal pass); a second run finds nothing, `--dry-run` only lists the paths.

### `v4.5.1`: Entity Model Slimming (Step 16)
- The separate risk, spike and checklist entities were removed in `debt--entity-model-slimming`; `step_slim_entity_model` converts what `.along/RISKS/`, `.along/SPIKES/` and `.along/CHECKLISTS/` still hold:
  - a risk becomes a `debt--<slug>` issue tagged `risk` (severity -> priority, mitigation -> `## Mitigation`); a resolved or mitigated risk is closed as `done` in `ISSUES/done/`;
  - a spike becomes a `spike--<slug>` issue (hypothesis and outcome -> sections, `resulting_adr` -> `related`); a concluded spike is closed as `done`;
  - front-matter references are rewritten (`risk--x` or a bare risk slug -> `debt--x`);
  - the scaffolded `pre-commit.md` and `stage-completion.md` are discarded after a backup (the completion checklist lives in `AGENTS.md` / `.along/PROTOCOL.md` and is printed by `along wrap`); any other checklist moves to `docs/topic--<slug>.md`.
- The emptied folders are removed. A collision is kept and reported, every removal is backed up to `.along/.migration-backup/`.
- Runs on every migration, including an up-to-date repository (as a heal pass), so `along update` applies it; a second run finds nothing, `--dry-run` only lists the operations.

### `v4.6.1`: Relocate Protocol Reference to `.along/PROTOCOL.md` (Step 17)
- Relocates the managed protocol reference out of `docs/topic--along-protocol.md` into `.along/PROTOCOL.md` (`step_relocate_protocol_reference`) so internal protocol prose does not leak into `docs/INDEX.md` or static site exports (`bug--protocol-leaks-into-docs`).
- If `docs/topic--along-protocol.md` carries Along's managed marker, it is discarded and regenerated at `.along/PROTOCOL.md` for the active gate strictness profile; a hand-edited file without the marker is left untouched with a warning.
- Runs as a standalone heal pass (`legacy_protocol_reference_exists`) even on an up-to-date repository.

### Unified Repository Configuration `.along/config.yaml` (Step 18)
- Migrates legacy repository configuration files (`along.json`, `along.yaml`, `along.yml`, `.along/config.json`, `.along/config.yml`, discovered via `alongkit.yamlcfg.find_legacy_repo_files`) into tracked `.along/config.yaml` (`step_migrate_repo_config`, calling `alongkit.repoconfig.migrate_repo_config`).
- Shares the transactional multi-source engine (`alongkit.yamlcfg.migrate_legacy_files`) with host config migration, with no in-repo backup copy (git history is the backup). Literal secrets move to git-ignored `.along/.env` (refusing to write if not ignorable); forbidden host-only keys are stripped with warnings.
- Runs as a standalone heal pass on up-to-date repositories, and respects `--dry-run`. If `.along/config.yaml` already exists alongside stale legacy files, leaves `.along/config.yaml` untouched and warns.

### Closed Issues Archived by Month (Step 19)
- Moves every flat `.along/ISSUES/done/<key>.md` and its `<key>/` folder into `.along/ISSUES/done/YYYY/MM/` by its `completed` date (`step_partition_done_archive`, calling `alongkit.entities.archive.partition_legacy`) [debt--done-archive-month-partition].
- An entry without a parseable `completed` is placed by the date of its last commit, else its file time; the run lists each such placement. Two entries with the same key and the same destination stop with an error and move nothing for that key.
- Tracked files move with `git mv`, so `git log --follow` keeps their history. Relative Markdown links that pointed at a moved file or folder are rewritten in every `*.md` of the repository (backups, caches, `node_modules/` and `.git/` skipped), and links inside a moved file are rebased for its new depth. `ISSUES.md` is recompiled afterwards.
- Creates `.along/.cache/` (the issue index cache, self-ignored) and adds `.along/ISSUES/done/` to `.rgignore` and to an existing `.code-review-graph-ignore`.
- Runs as a heal pass on up-to-date repositories while flat entries remain; a second run finds none and does nothing. `--dry-run` prints the move list and the link count. The state directory is backed up before the first change.

