---
protocol: along
protocol_version: "4.9.1"
slug: nested-subproject-test-run
type: bug
status: done
completed: 2026-12-19
priority: high
created: 2026-12-16
updated: 2026-12-19
agent: claude-code
tags: [wrap, test-runner, subprojects, monorepo]
blocked_by: [debt--unified-repo-config-yaml]
related: [bug--worktree-lifecycle-context-gaps, debt--unified-repo-config-yaml]
plan_status: approved
---

# wrap/test.py run npm/pnpm test inside nested subprojects, creating lockfiles and violating AGENTS invariants

## Problem
`along wrap` and `test.py` run `npm test` / `pnpm -r` inside nested subprojects (templates/app, src/app-core). This creates `pnpm-lock.yaml` and `node_modules/.pnpm` in the child, triggers the "test run changed the working tree" warning, and breaks the src/app-core/AGENTS.md invariant ("never run pnpm directly inside src/app-core within a Mempart checkout"). Auto-detection also selects `python -m unittest` with 0 tests while vitest and pytest already pass, which forces bypasses.

## Requirements
- REQ-1: test.py MUST delegate to the monorepo root runner when the target is a nested workspace member, or skip with an explicit message.
- REQ-2: Runner auto-detection MUST NOT select a runner that discovers 0 tests when another configured runner passed.

## Open Questions (For Maintainer Review)
- **Q1 (Fallback behavior & monorepo delegation)**: Coordinate with `bug--worktree-lifecycle-context-gaps` (worktree path prefix stripping in `.along/scripts/test.py` `ALONG_ATTRIBUTED_FILES`) and verify how `along wrap` finds the monorepo root test command cleanly without leaving lockfiles in child packages.

## Acceptance Criteria
- [x] Wrap in a nested workspace creates no lockfile or node_modules in the child
- [x] Auto-detection ignores a 0-test runner
- [x] Automated tests passing
- [x] Automated tests passing
