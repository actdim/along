# Execution Plan: Fix Reactive SearchModal Dialog Updates

Execution Mode: Direct

Order in Roadmap: #4 (Independent UI bugfix; verified via Vitest and `#2: tests/webdev/dashboard-visual-smoke/`)

## Goal

Fix frozen controlled input (`input[placeholder*="Search across Knowledge Base"]`) and stale result rendering inside `packages/dashboard-ui/src/components/SearchModal.tsx`, rebuild local `dashboard/ui/dist/`, and verify live SearchModal query filtering in both Vitest and Chrome for Testing.

## Architecture & Invariants (Critical Guardrails)

1. **Strict `@actdim/dynstruct` / `@actdim/ui-core` Compliance (`ADR-2026-08-28`)**:
   - Zero raw React `useState` / `useEffect` hooks and zero TypeScript `any` or `as` casts.
   - Root cause: `useDialog` (`@actdim/dynstruct-mui/Dialog`) only observes its own `DialogStruct` props (`open`); inline JSX inside `content: () => (...)` reading outer `m.query` / `m.results` is NOT wrapped in an observer component, so MobX mutations on `SearchModal`'s model never re-render the dialog body while `m.isOpen` stays `true`.
   - Fix pattern: Extract a dedicated child Dynstruct component `useSearchModalBody` (`SearchModalBodyStruct`) in `SearchModal.tsx` with reactive props bound via `bindProp(() => m, 'query')`, `bindProp(() => m, 'activeTypeFilter')`, `bindProp(() => m, 'results')`, `bindProp(() => m, 'loading')` and callbacks (`onQueryChange`, `onFilterChange`, `onSelectResult`, `onClose`), register `body: useSearchModalBody(...)` under `SearchModal`'s `children`, and render `content: () => <c.children.Body />` inside `useDialog`.
2. **Async Search Race Guard**:
   - In `performSearch(queryText)`, guard the `await c.msgBus.request({ channel: 'API.DASHBOARD.SEARCHKB', ... })` continuation with a monotonic request counter (or `if (m.query !== queryText) return;`) so an older in-flight API response never overwrites newer keystrokes or a cleared empty query.
3. **`pnpm` CLI & Gitignore Rules**:
   - Use `pnpm --dir packages/dashboard-ui ...` (NEVER `pnpm --prefix`, which `pnpm` rejects as an unknown option).
   - Note `dashboard/ui/dist/` is intentionally gitignored (`.gitignore` line 42): rebuild it locally so `along dash --web` and WebDev browser tests serve the updated bundle, and do NOT force-add `dashboard/ui/dist/` to Git.

## Steps

### Step 1: Refactor `SearchModal` Dialog Body into Reactive Dynstruct Child & Add Vitest Coverage (`REQ-1`)
1. Update `packages/dashboard-ui/src/components/SearchModal.tsx`:
   - Define `SearchModalBodyStruct` and `useSearchModalBody` using `useComponent` + `@actdim/ui-core` `tw(...)` tokens (zero `any`/`as`, zero raw React state).
   - Wire `children.body` with `bindProp` bindings and render `<c.children.Body />` inside `useDialog({ content: () => <c.children.Body /> })`.
   - Add stale-response check in `performSearch` so out-of-order `SEARCHKB` responses cannot overwrite `m.results` or `m.loading` for a newer `m.query`.
2. Add a hermetic component test in `packages/dashboard-ui/src/` (Vitest) verifying that opening `SearchModal` and typing into the search input updates `input.value`, filters results across `all` / `kb` / `issue` pills, and clears results when emptied.

### Step 2: Typecheck, Test, Rebuild Local Bundle & Browser Smoke Verification (`REQ-1`)
1. Run `pnpm --dir packages/dashboard-ui run typecheck`, `pnpm --dir packages/dashboard-ui run test`, and `pnpm --dir packages/dashboard-ui run build` (refreshing untracked `dashboard/ui/dist/`).
2. Update `tests/webdev/dashboard-visual-smoke/scenario.yaml` (created in `#2`) to type a query (e.g. `"protocol"`) into `SearchModal`, assert the input value updates and result cards render (replacing the `"Type to start searching..."` placeholder), and close with `Escape`; run `along webdev validate --strict` and `along webdev run`.

## Verification Plan
- `pnpm --dir packages/dashboard-ui run typecheck`
- `pnpm --dir packages/dashboard-ui run test`
- `pnpm --dir packages/dashboard-ui run build`
- `python scripts/along_webdev.py validate tests/webdev/dashboard-visual-smoke/scenario.yaml --strict`
- `python scripts/along_webdev.py run tests/webdev/dashboard-visual-smoke/scenario.yaml`
- `python .along/scripts/test.py -q`

## Revision 2 (2026-12-07T23:49:40Z, along plan revise)

Reason: Real browser verification of SearchModal typing exposed uncached, unlocked collector.collect_all() in /api/kb/search hanging across 8 concurrent keystroke requests

### Step 2 Addendum: Thread-Safe `EntityCollector` Freshness Cache for Per-Keystroke `/api/kb/search` (`REQ-1`)
- In `dashboard/core/collector.py`, serialize `EntityCollector.collect_all()` with `threading.RLock`, perform atomic attribute swap from a staging collector so concurrent readers never observe cleared lists, and expose `ensure_fresh(max_age_seconds: float = 5.0)`.
- In `dashboard/api/kb_api.py`, switch `get_kb_engine` from uncached `collector.collect_all()` to `collector.ensure_fresh()` so typing a multi-character query into `SearchModal` does not spawn concurrent full-repo YAML scans across 450+ markdown files.
- Add unit tests in `tests/test_kb_search.py` covering `EntityCollector.ensure_fresh()` caching, forced `collect_all()` refresh, and concurrent `/api/kb/search` safety.
