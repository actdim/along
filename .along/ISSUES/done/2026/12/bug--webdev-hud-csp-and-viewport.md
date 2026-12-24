---
protocol: along
protocol_version: "4.9.1"
slug: webdev-hud-csp-and-viewport
type: bug
status: done
completed: 2026-12-06
priority: high
created: 2026-12-06
updated: 2026-12-06
agent: antigravity
tags: [webdev, dashboard, ui, bug]
blocked_by: []
related: []
verify: {tests: required, scope: '', reason: '', tracked_by: '', checks: []}
plan_status: approved
---

# Fix webdev HUD CSP eval, dual window, and responsive dashboard viewport

Three defects break the interactive WebDev demo (`tests/fixtures/webdev/demo_dashboard_interactive.py`) and live browser dashboard experience:
1. `_HUD_INSTALL_JS` in `scripts/alongkit/webdev/steps.py` evaluates `until_js` inside the page via `(0, eval)('(' + cfg.untilJs + ')')`. Pages with strict CSP (`script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net`, including the Along Dashboard) throw `EvalError`, which `checkCondition()` catches and turns into `false`, blocking `Continue` even after the user completes the required input.
2. `scripts/alongkit/webdev/runner.py` creates a new Playwright context via `b_inst.new_context(...)` after `browser.launch_cft()` already opened Chrome's default `New Tab` window, resulting in two browser windows on screen.
3. `runner.py` locks the Playwright viewport to `1440x900` even for interactive fluid runs, and `packages/dashboard-ui/src/App.tsx` + `Header.tsx` cap content width at `max-w-7xl` (`1280px`), preventing the dashboard from expanding when the browser window is widened.

## Requirements
- REQ-1: `_execute_wait_for_user` in `scripts/alongkit/webdev/steps.py` MUST evaluate `until_js` via Playwright `page.evaluate(...)` (CSP-safe) and sync readiness state into the HUD without using in-page `eval()`, and preserve validation error feedback without immediate 250ms overwrite.
- REQ-2: `scripts/alongkit/webdev/runner.py` MUST ensure only a single browser window is visible during scenario execution by closing any pre-existing default blank startup pages/contexts after opening the scenario page (or reusing cleanly without leaking an extra `New Tab` window).
- REQ-3: `scripts/alongkit/webdev/session.py`, `runner.py`, and `tests/fixtures/webdev/demo_dashboard_interactive.py` MUST support fluid window-sized viewports (`viewport: "fluid"` / `no_viewport=True`), and `packages/dashboard-ui/src/App.tsx` + `Header.tsx` MUST remove the `max-w-7xl` width cap so the dashboard adapts smoothly to wider browser windows (with rebuilt `dashboard/ui/dist`).

## Acceptance Criteria
- [x] Interactive `wait_for_user` `until_js` evaluates cleanly under strict CSP (`unsafe-eval` disallowed) and enables `Continue` in both live interactive and `--simulate` modes.
- [x] `along webdev run` / `demo_dashboard_interactive.py` opens only one browser window (no leftover `New Tab` window).
- [x] Interactive dashboard expands across the full browser window width when resized (`fluid` viewport + responsive `dashboard-ui` layout rebuilt to `dashboard/ui/dist`).
- [x] Python test suite (`python .along/scripts/test.py`), dashboard UI tests (`npm test`, `npm run build` in `packages/dashboard-ui`), and `demo_dashboard_interactive.py --simulate --headless` pass.
