---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-08
slug: dashboard-search-modal-input
agent: antigravity
branch: main
commit: 9ef740f
summary: Fix reactive SearchModal dialog rendering and async race guard
issues_advanced: []
issues_completed: [bug--dashboard-search-modal-input]
decisions: []
files: [.along/ISSUES/bug--dashboard-search-modal-input.md, dashboard/api/kb_api.py, dashboard/core/collector.py, packages/dashboard-ui/src/components/SearchModal.test.tsx, packages/dashboard-ui/src/components/SearchModal.tsx, tests/test_kb_search.py, tests/webdev/dashboard-visual-smoke/scenario.yaml]
---

# Session: Dashboard search modal input

## Summary
Fix reactive SearchModal dialog rendering and async race guard

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: dashboard-search-modal-input
- 2026-12-07T23:40:08Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T23:40:41Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T23:40:46Z step 1: pending -> in-progress
- 2026-12-07T23:42:53Z edit packages/dashboard-ui/src/components/SearchModal.tsx
- 2026-12-07T23:44:40Z edit packages/dashboard-ui/src/components/SearchModal.test.tsx (x5)
- 2026-12-07T23:45:14Z step 1: in-progress -> passed
- 2026-12-07T23:45:14Z step 2: pending -> in-progress
- 2026-12-07T23:46:25Z edit tests/webdev/dashboard-visual-smoke/scenario.yaml
- 2026-12-07T23:49:40Z plan recorded: revision 2 (along plan revise): Real browser verification of SearchModal typing exposed uncached, unlocked collector.collect_all() in /api/kb/search hanging across 8 concurrent keystroke requests
- 2026-12-07T23:49:56Z edit dashboard/core/collector.py
- 2026-12-07T23:49:57Z edit dashboard/api/kb_api.py
- 2026-12-07T23:50:11Z edit tests/test_kb_search.py
- 2026-12-07T23:53:53Z step 2: in-progress -> passed
- 2026-12-07T23:53:59Z edit .along/ISSUES/bug--dashboard-search-modal-input.md

### Review step-1

#### Step 1 Review: Reactive Dynstruct Child Body + Race Guard + Vitest

##### Summary of Verification
- Refactored `packages/dashboard-ui/src/components/SearchModal.tsx` to extract `SearchModalBodyStruct` / `useSearchModalBody` as a dedicated child Dynstruct component bound via `bindProp(() => m, 'query')`, `bindProp(() => m, 'activeTypeFilter')`, `bindProp(() => m, 'results')`, and `bindProp(() => m, 'loading')` with callbacks (`onQueryChange`, `onFilterChange`, `onSelectResult`, `onClose`), registered under `SearchModal` `children.body` and rendered via `content: () => <c.children.Body />` inside `useDialog`.
- Verified zero React `useState` / `useEffect` hooks and zero TypeScript `any` or `as` casts across `SearchModal.tsx` and `SearchModal.test.tsx`.
- Added monotonic per-instance `searchSeq` counter (`ComponentImpl` internals `c._.searchSeq`) and `requestId !== c._.searchSeq || m.query !== queryText` race guard in `performSearch(queryText)` so out-of-order `API.DASHBOARD.SEARCHKB` responses or cleared queries cannot overwrite newer state or `m.loading`.
- Added hermetic Vitest DOM and race-guard tests in `packages/dashboard-ui/src/components/SearchModal.test.tsx` covering dialog opening, typing into the controlled input, filtering across `all` / `kb` / `issue` pills, clearing results, and stale response rejection.
- Executed `pnpm --dir packages/dashboard-ui run typecheck` (passed, exit code 0) and `pnpm --dir packages/dashboard-ui run test` (4 files, 19 tests passed).
- Executed `along graph-impact packages/dashboard-ui/src/components/SearchModal.tsx` and `python scripts/along_exec.py sanitize` (1482 files scanned, no banned characters).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [SearchModal.tsx, SearchModal.test.tsx non-empty and verified]
- Automated Tests: EXECUTED (PASS) [pnpm --dir packages/dashboard-ui run typecheck; pnpm --dir packages/dashboard-ui run test (4 files, 19 tests)]
- Diff Scope Audit: EXECUTED (PASS) [scoped to SearchModal.tsx and SearchModal.test.tsx]
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: EXECUTED (PASS) [along graph-impact (code_review_graph): 4 nodes changed, 15 impacted]
- Documentation Parity: SKIPPED (no public interface or doc surface changes in Step 1)
- Clean Typography: EXECUTED (PASS) [python scripts/along_exec.py sanitize: 1482 files scanned, 0 banned chars]

VERDICT: PASS

### Review step-2

#### Step 2 Review: Typecheck, Test, Rebuild Local Bundle, Backend Search Cache & Browser Smoke Verification

##### Summary of Verification
- Executed `pnpm --dir packages/dashboard-ui run typecheck` (passed, exit code 0).
- Executed `pnpm --dir packages/dashboard-ui run test` (4 files, 19 tests passed).
- Executed `pnpm --dir packages/dashboard-ui run build` (rebuilt local gitignored `dashboard/ui/dist/` cleanly; verified untracked in Git).
- Updated `tests/webdev/dashboard-visual-smoke/scenario.yaml` to type `"protocol"` into `SearchModal`, wait for and assert `input.value === 'protocol'`, result cards (`h4`), and replacement of `"Type to start searching..."`, capture `05-search-modal.png`, and dismiss with `Escape`.
- During live Chrome verification, typing `"protocol"` exposed an uncached, unlocked `collector.collect_all()` bottleneck in `dashboard/api/kb_api.py` (`get_kb_engine`) causing 8 concurrent `/api/kb/search` keystroke requests to re-scan 450+ files concurrently and hang. Recorded `Revision 2` in `.along/ISSUES/bug--dashboard-search-modal-input/plan.md` via `along plan revise`, added thread-safe `RLock` + atomic swap `collect_all()` + `ensure_fresh(max_age_seconds=5.0)` in `dashboard/core/collector.py`, switched `get_kb_engine` to `collector.ensure_fresh()`, and added `TestDashboardCollectorCaching` in `tests/test_kb_search.py`.
- Executed `uv run --project . pytest -q tests/test_kb_search.py` (25 passed).
- Executed `python scripts/along_webdev.py validate tests/webdev/dashboard-visual-smoke/scenario.yaml --strict` (`2 check(s)` valid) and `python scripts/along_webdev.py run tests/webdev/dashboard-visual-smoke/scenario.yaml` (`2 PASS, 0 FAIL, 0 NOT RUN` in real Chrome for Testing; verified `testing/dashboard-visual-smoke/05-search-modal.png` and confirmed `dashboard` service stopped cleanly via `serve status`).
- Executed `python scripts/along_kb_sync.py --check`, `python scripts/along_exec.py sanitize` (1484 files scanned, no banned characters), `along graph-impact` (on `collector.py` and `kb_api.py`), and `python .along/scripts/test.py -q` (2140 passed, 18 skipped, 952 subtests passed; 2 unittest tests OK).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [all modified files non-empty and parsed cleanly]
- Automated Tests: EXECUTED (PASS) [dashboard-ui vitest 4 files / 19 tests; pytest tests/test_kb_search.py 25 passed; test.py -q 2140 passed, 18 skipped, 952 subtests passed; webdev CfT smoke 2 PASS, 0 FAIL]
- Diff Scope Audit: EXECUTED (PASS) [scoped to SearchModal.tsx, SearchModal.test.tsx, scenario.yaml, dashboard/core/collector.py, dashboard/api/kb_api.py, tests/test_kb_search.py, and plan.md]
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: EXECUTED (PASS) [along graph-impact (code_review_graph) on SearchModal.tsx, collector.py, kb_api.py]
- Documentation Parity: EXECUTED (PASS) [python scripts/along_kb_sync.py --check: 39 subproject + 761 repo relative links verified]
- Clean Typography: EXECUTED (PASS) [python scripts/along_exec.py sanitize: 1484 files scanned, 0 banned chars]

VERDICT: PASS
