---
protocol: along
protocol_version: "4.9.1"
slug: workspace-root-hygiene-guards
type: feat
status: done
completed: 2026-12-04
priority: medium
created: 2026-12-04
updated: 2026-12-04
agent: antigravity
tags: [hygiene, doctor, wrap, tests]
blocked_by: []
related: []
plan_status: approved
---

# Add minimal workspace root hygiene guards in hermetic tests, doctor, and wrap

Prevent silent repository-root clutter from test temp directories and unexpected top-level files/folders using three minimal, zero-state guards:

1. `tests/hermetic.py`: fail fast if `tempfile.mkdtemp()` resolves inside `REPO_ROOT`.
2. `along doctor`: detect empty untracked, non-ignored directories in the repository root (which `git status` cannot see).
3. `along wrap`: block introducing brand-new top-level entries not present in `HEAD` (excluding standard Along protocol files) unless `--allow-new-root` is explicitly passed, and warn if unattributed dirty files remain in the working tree.

## Requirements
- REQ-1: `tests/hermetic.py` MUST refuse temporary fixture creation when the resolved temp directory lies inside `REPO_ROOT`.
- REQ-2: `along doctor` MUST report empty untracked, non-ignored directories in the repository root as a warning.
- REQ-3: `along wrap` MUST reject commits that introduce new top-level repository entries absent from `HEAD` (excluding `.along`, `AGENTS.md`, `CLAUDE.md`, `.gitattributes`, `llms.txt`, `llms-full.txt`, `docs`) unless `--allow-new-root` is passed, and MUST print a warning if unattributed dirty files remain in the working tree.

## Acceptance Criteria
- [x] `tests/hermetic.py` raises `RuntimeError` if `mkdtemp()` resolves inside `REPO_ROOT`.
- [x] `lifecycle.empty_untracked_root_dirs(repo_root)` detects empty non-ignored root dirs and `along doctor` reports them.
- [x] `lifecycle.new_root_entries(repo_root, paths)` detects new top-level entries vs `HEAD`, and `along wrap` blocks them unless `--allow-new-root` is given.
- [x] Hermetic unit tests cover all three guards and pass cleanly.
