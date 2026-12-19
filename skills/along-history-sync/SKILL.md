---
name: along-history-sync
description: Reconstruct and reconcile .along/ project history (ISSUES, MILESTONES, SESSIONS, HISTORY.md) from Git commits, tags, and PRs. Use when initializing on an existing git repo or when invoking /along-history-sync.
---

# Along History Sync (`/along-history-sync`)
Analyzes Git commits, tags, and PRs to synthesize missing `.along/` entities (`ISSUES/done/`, `MILESTONES/`, `SESSIONS/`, `HISTORY.md`) with `protocol: along`.

## When to use
- **Onboarding Existing Repositories**: When running `/along-init` on an existing repository with prior Git commit history.
- **Retroactive Entity Synchronization**: When commits were made without session logs or tracked issues.
- **Milestone & Release Reconstruction**: Reconstruct past releases from Git tags and changelogs.

## Usage

```bash
along history-sync [repo_root] [--check] [--gaps] [--synthesize] [--limit <N>]
```
*(Or fallback: `python ~/.along/bin/along_exec.py history-sync` or `/along-history-sync`)*

### CLI Flags
- `--check`: Inspect and report unmapped commits without modifying `.along/` files (default).
- `--gaps`: Report commits that name no issue, or name a closed/unknown issue, and have no `HISTORY.md` line (report only; writes nothing; cannot be combined with `--synthesize`).
- `--synthesize` / `--apply`: Retroactively generate missing done issues (`.along/ISSUES/done/`), session logs (`.along/SESSIONS/`), and update `HISTORY.md`.
- `--limit <N>`: Maximum number of commits to scan (default: 100).
- `--json`: Output report in structured JSON format.
- `--quiet` / `-q`: Minimal output.
