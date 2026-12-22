---
protocol: along
protocol_version: "4.9.1"
slug: root-pnpm-lockfile-from-build
type: bug
status: done
completed: 2026-12-22
priority: low
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# npm run build leaves a stray root pnpm-lock.yaml

## Problem
The root `package.json` runs `build:ui` as `pnpm --filter @along/dashboard-ui build`. Run from the repo root, it wrote a new untracked `pnpm-lock.yaml` in the root (created 2026-12-21 02:23, during the 5.0 release check's `npm run build`). The repo has no `pnpm-workspace.yaml`; the tracked lockfile is `packages/dashboard-ui/pnpm-lock.yaml`. The stray root file showed up in `git status` as an unexplained change.

## Requirements
- REQ-1: `npm run build` MUST NOT create or change any lockfile outside `packages/dashboard-ui/`.
- REQ-2: The build MUST keep using the tracked `packages/dashboard-ui/pnpm-lock.yaml` (for example `pnpm -C packages/dashboard-ui build`, or a declared workspace with one root lockfile - pick one and record it).

## Resolution
Chosen option (REQ-2): no root workspace; the package keeps its own lockfile, as CI already does. `package.json` `build` is `npm run build:ui` and `build:ui` is `pnpm -C packages/dashboard-ui run build`; `.along/scripts/build.py` runs `pnpm -C <ui_dir> run build`. Root cause: pnpm 12 runs an implicit install before `pnpm run` in its working directory, so any `pnpm run` / `pnpm --filter` from the root wrote a root lockfile and pruned the root `node_modules/.pnpm`. Details in `plan.md` Revision 2.

## Acceptance Criteria
- [x] After `npm run build` on a clean checkout, `git status` shows no new lockfile in the root. Evidence: root `pnpm-lock.yaml` removed, then `npm run build` and `python .along/scripts/build.py`; `git status --porcelain` lists no lockfile (2026-12-22).
- [x] The dashboard build still succeeds and uses the tracked lockfile. Evidence: both runs end with Vite `built in ~2.5s`; `packages/dashboard-ui/pnpm-lock.yaml` unchanged after `pnpm -C packages/dashboard-ui install --frozen-lockfile`.
- [x] Automated tests passing. Evidence: `python .along/scripts/test.py -q`: 2851 passed, 24 skipped.
