# Plan: bug--webdev-hud-csp-and-viewport

Execution Mode: Direct (focused 3-part bugfix with already-verified root causes across `scripts/alongkit/webdev/` and `packages/dashboard-ui/`)

## Context
1. **CSP `unsafe-eval` blocks `until_js` in live HUD (`scripts/alongkit/webdev/steps.py`)**:
   `_HUD_INSTALL_JS` runs `(0, eval)('(' + cfg.untilJs + ')')` inside the page context, which throws `EvalError` under the dashboard's `script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net` policy. `checkCondition()` swallows the error and returns `false`, and `setInterval(refreshHint, 250)` overwrites the red validation message after 250ms.
2. **Dual browser window (`scripts/alongkit/webdev/runner.py`)**:
   `browser.launch_cft()` opens Chrome with its default `New Tab` window, and `runner.py` then calls `b_inst.new_context(...)` + `ctx.new_page()`, leaving two windows open.
3. **Non-adaptive dashboard width (`scripts/alongkit/webdev/session.py`, `runner.py`, `tests/fixtures/webdev/demo_dashboard_interactive.py`, `packages/dashboard-ui/src/`)**:
   `runner.py` locks Playwright's viewport to `1440x900` even for interactive runs, and `App.tsx` + `Header.tsx` cap layout width with `max-w-7xl` (`1280px`).

## Phased Implementation

### Phase 1: CSP-Safe `until_js` Evaluation in `scripts/alongkit/webdev/steps.py`
- Update `_HUD_INSTALL_JS` and `_execute_wait_for_user`:
  - Remove reliance on in-page `(0, eval)(cfg.untilJs)` when `hasUntilJs` is true; instead check `Boolean(window.__along_user_state__ && window.__along_user_state__.conditionMet)` (while keeping `untilSelector` DOM checks in JS).
  - Track `errorUntil` timestamp on failed Continue clicks so `refreshHint` preserves the red validation message for 2s (unless `checkCondition()` turns true).
  - In `_execute_wait_for_user`:
    - Before `simulate_js` Continue click, evaluate `until_js` via `page.evaluate(until_js)` (CDP context, CSP-exempt) and update `window.__along_user_state__.conditionMet`.
    - In the live `while time.monotonic() < deadline` loop, evaluate `until_js` via `page.evaluate(until_js)` on each poll tick and push `conditionMet` to `window.__along_user_state__.conditionMet`.

### Phase 2: Single Browser Window & Fluid Viewport Support
- In `scripts/alongkit/webdev/session.py` (`parse_viewport_spec`):
  - Add `"fluid"`, `"responsive"`, `"window"`, `"none"` handling returning `{"viewport": None, "no_viewport": True, "is_mobile": False, "has_touch": False, "device_scale_factor": 1.0}`.
- In `scripts/alongkit/webdev/runner.py`:
  - Record `initial_contexts = list(getattr(b_inst, "contexts", []) or [])` before creating `ctx = b_inst.new_context(...)` and `page = ctx.new_page()`, then close pages in `initial_contexts` (excluding `ctx`) right after `page` is created so only one Chrome window remains open.
  - When `vp_opts.get("no_viewport")` or `vp_opts.get("viewport") is None`, pass `no_viewport=True` to `b_inst.new_context(...)` (omitting `viewport` and `device_scale_factor` so Playwright lets the page resize freely with the browser window).
- In `tests/fixtures/webdev/demo_dashboard_interactive.py`:
  - Set `"viewport": "fluid"` in `defaults` so the interactive demo adapts to browser window resizing.

### Phase 3: Responsive Full-Width Dashboard UI
- In `packages/dashboard-ui/src/components/Header.tsx` and `packages/dashboard-ui/src/App.tsx`:
  - Replace `max-w-7xl mx-auto` with `w-full` (keeping `px-4 sm:px-6 lg:px-8`) on the header container, tab bar container, and `<main>` container so all dashboard tabs expand smoothly with the window.
- Rebuild `packages/dashboard-ui` (`npm run build`) to update `dashboard/ui/dist/`.

### Phase 4: Comprehensive Tests & Verification
- Add unit tests in `tests/test_webdev_engine.py`:
  - `wait_for_user` live polling loop with `until_js` evaluated via `page.evaluate(until_js)` (CSP-safe, no in-page `eval`), verifying `conditionMet` updates and confirmation succeeds.
  - `wait_for_user` with `simulate_js` + `until_js` (both false-rejection and true-pass paths).
  - `session.parse_viewport_spec` for `"fluid"`, `"window"`, `"responsive"`, `"none"` returning `no_viewport=True` and `viewport=None`.
- Add unit tests in `tests/test_webdev_interactive.py`:
  - `runner.run_scenario` closes pre-existing startup `New Tab` pages/contexts after `ctx.new_page()` so only a single browser window remains.
  - `runner.run_scenario` passes `no_viewport=True` (without fixed `viewport` lock) to `b_inst.new_context` when `viewport: "fluid"` is configured.
- Add Vitest UI tests in `packages/dashboard-ui/src/App.test.tsx`:
  - Verify `Header` and `App` layout wrappers (`header > div`, tab bar wrapper, `main`) use `w-full` without `max-w-7xl` width cap.
- Run full verification suite:
  - `python .along/scripts/test.py`
  - `npm test`, `npm run typecheck`, and `npm run build` in `packages/dashboard-ui`
  - `python tests/fixtures/webdev/demo_dashboard_interactive.py --simulate --headless`
  - Live Playwright check against `http://127.0.0.1:8765/` verifying real keyboard typing turns the HUD status green under the real CSP header and only one browser page/window stays open.
