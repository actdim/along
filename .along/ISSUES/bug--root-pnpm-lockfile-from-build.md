---
protocol: along
protocol_version: "4.9.1"
slug: root-pnpm-lockfile-from-build
type: bug
status: open
priority: low
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: []
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: []
---

# npm run build leaves a stray root pnpm-lock.yaml

## Problem
The root `package.json` runs `build:ui` as `pnpm --filter @along/dashboard-ui build`. Run from the repo root, it wrote a new untracked `pnpm-lock.yaml` in the root (created 2026-12-21 02:23, during the 5.0 release check's `npm run build`). The repo has no `pnpm-workspace.yaml`; the tracked lockfile is `packages/dashboard-ui/pnpm-lock.yaml`. The stray root file showed up in `git status` as an unexplained change.

## Requirements
- REQ-1: `npm run build` MUST NOT create or change any lockfile outside `packages/dashboard-ui/`.
- REQ-2: The build MUST keep using the tracked `packages/dashboard-ui/pnpm-lock.yaml` (for example `pnpm -C packages/dashboard-ui build`, or a declared workspace with one root lockfile - pick one and record it).

## Acceptance Criteria
- [ ] After `npm run build` on a clean checkout, `git status` shows no new lockfile in the root.
- [ ] The dashboard build still succeeds and uses the tracked lockfile.
- [ ] Automated tests passing
