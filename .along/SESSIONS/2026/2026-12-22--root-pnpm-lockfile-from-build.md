---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-22
slug: root-pnpm-lockfile-from-build
agent: claude-code
branch: main
commit: dc193955
summary: 'Dashboard build runs inside its package (pnpm -C packages/dashboard-ui run build), root build calls it via npm; .along/scripts/build.py same. Root cause: pnpm 12 implicit install before pnpm run in the root wrote a stray root lockfile and pruned root node_modules/.pnpm. Verified: no root lockfile after npm run build and build.py, Vite build ok, tracked lockfile unchanged, 2851 tests passed.'
milestone: v5.1.0-language-ecosystem-expansion
issues_advanced: []
issues_completed: [bug--root-pnpm-lockfile-from-build]
decisions: []
files: [.along/ISSUES/bug--root-pnpm-lockfile-from-build.md, .along/ISSUES/bug--root-pnpm-lockfile-from-build/plan.md, .along/scripts/build.py, package.json]
---

# Session: Root pnpm lockfile from build

## Summary
Dashboard build runs inside its package (pnpm -C packages/dashboard-ui run build), root build calls it via npm; .along/scripts/build.py same. Root cause: pnpm 12 implicit install before pnpm run in the root wrote a stray root lockfile and pruned root node_modules/.pnpm. Verified: no root lockfile after npm run build and build.py, Vite build ok, tracked lockfile unchanged, 2851 tests passed.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: root-pnpm-lockfile-from-build
- 2026-12-22T20:16:10Z edit .along/ISSUES/bug--root-pnpm-lockfile-from-build/plan.md
- 2026-12-22T20:18:10Z plan approved (along plan approve) approved_via: cli, plan_sha256: 79f4568aa164
- 2026-12-22T20:18:16Z edit package.json
- 2026-12-22T20:18:24Z edit .along/scripts/build.py
- 2026-12-22T20:19:19Z edit package.json
- 2026-12-22T20:19:49Z edit .along/ISSUES/bug--root-pnpm-lockfile-from-build/plan.md
- 2026-12-22T20:24:11Z edit .along/ISSUES/bug--root-pnpm-lockfile-from-build.md
