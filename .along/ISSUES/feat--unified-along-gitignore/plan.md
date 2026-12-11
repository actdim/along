# Plan: Centralize .along/ ignore rules into managed .along/.gitignore

Execution Mode: Role-Based

## Scope & Architecture
Unify all `.along/`-internal Git ignore rules into a single tracked `.along/.gitignore` file per Along context (root and nested subprojects), using a managed block (`# BEGIN ALONG-GITIGNORE (managed by along-init - do not edit by hand)` ... `# END ALONG-GITIGNORE`) analogous to `AGENTS.md` and `.gitattributes`.

### Canonical managed entries inside `.along/.gitignore`
```gitignore
# BEGIN ALONG-GITIGNORE (managed by along-init - do not edit by hand)
/.session/
/diagnostics/
/artifacts/
/.daemon/
/.drafts/
/.migration-backup/
/worktrees/
/.pending_worktrees.json
/dashboard.html
/DASHBOARD.md
# END ALONG-GITIGNORE
```
Rules:
- Leading `/` anchors every pattern to that `.along/` directory so nested `.along/` contexts stay self-contained and unrelated filenames deeper inside `.along/` (if any) are not matched accidentally.
- `.along/.gitignore` does NOT ignore itself: it is a committed, tracked file so every clone and worktree receives the rules immediately.
- User-authored rules outside the `# BEGIN ALONG-GITIGNORE` / `# END ALONG-GITIGNORE` markers are preserved verbatim on re-runs of `along init`, `along migrate --apply`, and runtime helpers.
- Legacy un-anchored or pre-managed `.along/.gitignore` files keep their existing lines outside the newly inserted managed block.

### Boundary for non-`.along/` files & consumer root `.gitignore`
- `.along-worktree.json` lives at the root of an isolated worktree checkout (outside `.along/`), so `worktree._ensure_git_exclude()` continues placing `.along-worktree.json` in `.git/info/exclude`, while `.along/worktrees/`, `.along/.pending_worktrees.json`, and `.along/.session/` are removed from `_ensure_git_exclude()`.
- Consumer repositories' root `.gitignore` files are never edited automatically by Along; instead, `migrate_protocol.py` and `along doctor` scan root `.gitignore` for redundant `.along/...` patterns and emit a `[WARN]` so the user can clean them up manually.
- In `actdim-along` itself, the `.along/...` section is removed from root `.gitignore` and `.along/.gitignore` is committed.

### Out of scope
- Untracking arbitrary user-committed `.along/` files beyond existing `step_untrack_diagnostics` (`diagnostics/`), unless already covered by `repochecks.check_untracked_exports` (`git rm --cached` stays explicit/safe).
- Moving or changing `.worktreeinclude`, `.gitattributes`, or non-`.along/` entries in root `.gitignore` (`node_modules/`, `dist/`, `.venv/`, `.opencode/`, `testing/`).

## Sequential Steps

### Step 0: Architectural Decision Record
- **Owner**: Architect.
- **Changes**: Record a new ADR via `/along-decision-sync` superseding the scattered `.gitignore` rules from `ADR-2026-08-31--session-scoped-blackboard-memory-and-role-contracts`, `ADR-2026-09-01--migration-never-deletes-a-destination` (backup `.gitignore` clause), and `ADR-2026-09-09--untracked-dashboard-artifacts-and-projection-policy` (root `.gitignore` clause) in favor of the single tracked, managed `.along/.gitignore`.
- **Verification**: `python scripts/along_exec.py lint` on the ADR and updated `DECISIONS.md` / `CONSTRAINTS.md`.

### Step 1: Shared managed `.along/.gitignore` helpers in `alongkit.scaffold`
- **Owner**: Core Engine (`scripts/alongkit/scaffold.py`, `scripts/alongkit/repo.py`, `scripts/alongkit/repochecks.py`).
- **Changes**:
  - In `scripts/alongkit/scaffold.py`:
    - Add `ALONG_GITIGNORE_BEGIN`, `ALONG_GITIGNORE_END`, `ALONG_GITIGNORE_BLOCK_RE`, `ALONG_GITIGNORE_ENTRIES`, `render_along_gitignore_block()`, `merge_along_gitignore(existing: Optional[str]) -> str`, and `ensure_along_gitignore(state_dir: str, mig=None) -> str`.
    - Add `find_duplicate_root_gitignore_rules(repo_root: str) -> List[str]` to detect `.along/...` rules in the enclosing repository root `.gitignore` matching Along-managed runtime paths.
    - Add `legacy_subdir_gitignore_paths(state_dir: str) -> List[str]` for `diagnostics/.gitignore`, `artifacts/.gitignore`, `.drafts/.gitignore`, `.migration-backup/.gitignore`.
  - In `scripts/alongkit/repo.py`:
    - Update `ensure_diagnostics_dir(repo_root)`: remove creation of `diagnostics/.gitignore`; when `repo_root and is_installed(repo_root)`, ensure `.along/.gitignore` contains the managed block via `scaffold.ensure_along_gitignore(state_dir(repo_root))`. Keep `~/.along/diagnostics/workspaces/...` untouched (no `.gitignore` needed globally).
  - In `scripts/alongkit/repochecks.py`:
    - Update `check_untracked_exports` messages for `dashboard.html`, `DASHBOARD.md`, `diagnostics/`, and `artifacts/` to reference `.along/.gitignore` (instead of root `.gitignore` or `.along/artifacts/.gitignore`).
- **Verification**: Unit tests for `merge_along_gitignore`, `ensure_along_gitignore`, `find_duplicate_root_gitignore_rules`, and `TestDiagnosticsPlacement` (`tests/test_hook_activation.py`, `tests/test_diagnostics_untracked.py`).

### Step 2: Wire `along init`, runtime helpers, and `worktree`
- **Owner**: Engine Integration (`scripts/along_init.py`, `scripts/alongkit/webdev/evidence.py`, `scripts/alongkit/drafts.py`, `scripts/alongkit/migration.py`, `scripts/alongkit/worktree.py`).
- **Changes**:
  - `scripts/along_init.py`:
    - Add `scaffold_along_gitignore(mig, root, report)` (called at both root and nested `.along/` contexts) using `scaffold.ensure_along_gitignore` so report tracks `created`/`updated`/`untouched` for `.along/.gitignore`.
    - Remove `write_if_missing` calls for `diagnostics/.gitignore` and `artifacts/.gitignore` in `scaffold_state_dir`.
  - `scripts/alongkit/webdev/evidence.py`:
    - `ensure_artifacts_dir(repo_root)`: stop writing `artifacts/.gitignore`; if `repo.is_along_state_dir(state_dir)`, ensure `.along/.gitignore`.
  - `scripts/alongkit/drafts.py`:
    - `drafts_dir(repo_root)`: stop writing `.drafts/.gitignore`; if `repo.is_along_state_dir(state_dir)`, ensure `.along/.gitignore`.
  - `scripts/alongkit/migration.py`:
    - `backup_root(state_dir)`: stop writing `.migration-backup/.gitignore`; if `repo.is_along_state_dir(state_dir)`, ensure `.along/.gitignore`.
  - `scripts/alongkit/worktree.py`:
    - `_ensure_git_exclude(repo_root)`: keep only `.along-worktree.json` in `.git/info/exclude`; remove `.along/worktrees/`, `.along/.pending_worktrees.json`, and `.along/.session/`.
- **Verification**: `python .along/scripts/test.py tests/test_scaffold_init.py tests/test_webdev_scenarios.py tests/test_issue_drafts.py tests/test_update_maintenance_friction.py tests/test_worktree_lifecycle.py -q`.

### Step 3: Migration Step 18, heal pass, and `along doctor`
- **Owner**: Migration & Diagnostics (`scripts/migrate_protocol.py`, `scripts/alongkit/commands/doctor.py`).
- **Changes**:
  - `scripts/migrate_protocol.py`:
    - Add `step_sync_along_gitignore(mig, repo_root)` (Step 18):
      1. Ensure `.along/.gitignore` exists and its managed block is current.
      2. Clean up legacy untracked subdirectory `.gitignore` files (`diagnostics/.gitignore`, `artifacts/.gitignore`, `.drafts/.gitignore`, `.migration-backup/.gitignore`) when they are not tracked in Git and contain only Along's legacy `*` / `*\n!.gitignore` content (if tracked or customized, warn instead of deleting blindly).
      3. Check enclosing repo root `.gitignore` via `scaffold.find_duplicate_root_gitignore_rules(repo_root)` and emit a `[WARN]` listing duplicate `.along/...` lines without modifying root `.gitignore`.
    - Wire the heal check into `_should_run_migrations` / `run_migrations` so repositories already at `CURRENT_PROTOCOL_VERSION` also receive `.along/.gitignore` healing when missing/stale or when legacy subdir `.gitignore`s exist.
  - `scripts/alongkit/commands/doctor.py`:
    - Add hygiene check reporting: (a) missing or outdated `.along/.gitignore` managed block, (b) lingering legacy subdirectory `.gitignore` files, and (c) duplicate `.along/...` patterns in root `.gitignore`.
- **Verification**: `python .along/scripts/test.py tests/test_migration.py tests/test_doctor.py -q` (and new migration/doctor cases).

### Step 4: Repository cleanup, tests, docs, and full gate
- **Owner**: QA & Docs (`.gitignore`, `.along/.gitignore`, `tests/*`, `docs/*`, `skills/along-webdev/SKILL.md`).
- **Changes**:
  - Update `actdim-along`: generate/commit `.along/.gitignore` and remove `.along/dashboard.html`, `.along/DASHBOARD.md`, `.along/.session/`, `.along/worktrees/`, `.along/.pending_worktrees.json`, `.along/diagnostics/`, `.along/.daemon/`, `.along/artifacts/` from root `.gitignore`. Remove local untracked `.along/diagnostics/.gitignore`, `.along/artifacts/.gitignore`, `.along/.drafts/.gitignore`, `.along/.migration-backup/.gitignore`.
  - Update existing tests asserting subdirectory `.gitignore` files (`tests/test_webdev_scenarios.py`, `tests/test_migration.py`, `tests/test_issue_drafts.py`, `tests/test_update_maintenance_friction.py`, `tests/test_hook_activation.py`, `tests/test_diagnostics_untracked.py`) and add new coverage in `tests/test_scaffold_init.py` and `tests/test_migration.py` (user lines preserved outside managed block, nested `.along/` context, legacy subdir cleanup, root `.gitignore` duplicate warning without mutation).
  - Update documentation (`docs/topic--architecture.md`, `docs/topic--migrations.md`, `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--skills-reference.md`, `docs/topic--webdev-verification.md`, `skills/along-webdev/SKILL.md`) and run `python scripts/along_kb_sync.py`.
- **Verification**: see Verification Plan.

## Verification Plan
- Targeted suites per step, then full suite: `python .along/scripts/test.py -q`.
- `python scripts/along_exec.py sanitize`
- `python scripts/along_exec.py lint`
- `python scripts/along_kb_sync.py --check`
- `python scripts/along_exec.py doctor` on `actdim-along` confirming zero `.along/.gitignore` / duplicate root `.gitignore` warnings.
- Hermetic manual smoke check on a temp git repo: `along init` -> verify `.along/.gitignore` exists and `git status` stays clean after writing into `.along/.session/`, `.along/diagnostics/`, `.along/artifacts/`, `.along/.daemon/`, `.along/.drafts/`, `.along/.migration-backup/`, and `.along/dashboard.html`.
