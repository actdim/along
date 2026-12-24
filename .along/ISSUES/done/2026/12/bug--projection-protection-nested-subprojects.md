---
protocol: along
protocol_version: "4.9.1"
slug: projection-protection-nested-subprojects
type: bug
status: done
completed: 2026-12-15
priority: high
created: 2026-12-15
updated: 2026-12-15
agent: antigravity
tags: [gates, projections, subprojects]
blocked_by: []
related: []
plan_status: approved
---

# Fix projection_protection false-positive with nested subproject External Children

When a parent `.along/` context contains an issue referenced via `parent:` by a child issue in a nested subproject (`<subproject>/.along/ISSUES/...`), `along issue sync` and `along git sync` scan nested contexts via `repo.find_agent_contexts()` and emit `External Children:` lines in `.along/ISSUES.md`.

However, `alongkit.gitgates._snapshot_from_index()` and `alongkit.gitgates._snapshot_from_tree()` only snapshot the exact `<root>/.along/` directories listed in `roots`, omitting nested subproject `.along/` trees when those subprojects were not part of `roots`. When `stale_projections()` recompiles `.along/ISSUES.md` inside that incomplete snapshot, `External Children:` lines are omitted and `projection_protection` fails with a false-positive violation in staged (`along gates check`) and CI/range (`along gates check --ci --range ...`) modes.

Additionally, `along gates check --range <range>` without `--ci` currently falls through to staged `check_pre_commit` instead of running `check_ci`.

## Requirements
- REQ-1: `alongkit.gitgates._snapshot_from_index` MUST include all tracked `.along/` files at or nested below each root in `roots` from the git index, so `compile_issues_board` resolves `External Children` identically to `along issue sync`.
- REQ-2: `alongkit.gitgates._snapshot_from_tree` MUST include all nested `.along/` contexts discovered under each root in `roots` via `repo.find_agent_contexts`, so `check_ci` / range mode resolves `External Children` identically to `along issue sync`.
- REQ-3: `alongkit.commands.gates.handle_gates_command` MUST route `--range <commit_range>` to `gitgates.check_ci` even when `--ci` is omitted.
- REQ-4: Regression tests in `tests/test_git_gate_enforcement.py` MUST verify that a parent `.along/` with a nested `<subproject>/.along/` child issue (`parent:` link, including in `done/`) passes `along gates check` in `--worktree`, staged (`pre-commit`), and commit-range (`--ci --range` / `--range`) modes, and still detects genuinely stale projections.

## Acceptance Criteria
- [x] `_snapshot_from_index` checks out nested `.along/` trees under requested `roots` from the git index.
- [x] `_snapshot_from_tree` copies nested `.along/` trees under requested `roots` from the working tree.
- [x] `along gates check --range <range>` invokes `check_ci` without requiring `--ci`.
- [x] Regression test covers parent `.along/` + nested `<subproject>/.along/` child issue (`parent:` link) across `--worktree`, staged, and commit-range modes.
- [x] Full test suite (`python .along/scripts/test.py`) passes.
