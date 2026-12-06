# Implementation Plan: `feat--webdev-dashboard-visual-testing`

- **Issue**: `feat--webdev-dashboard-visual-testing`
- **Execution Mode**: Role-Based
- **Complexity**: M-Size (scoped to `scripts/alongkit/webdev/`, `scripts/along_webdev.py`, `skills/along-webdev/SKILL.md`, `tests/`, and `docs/`)
- **Workspace**: inherit

## Architectural Decisions & Trade-offs

1. **Harness-First NL Translation (Remove Bespoke `compiler.py` & `webdev/local_llm.py`)**:
   - Along always runs inside an LLM-capable harness runtime (Antigravity, Claude Code, Codex, Cursor, OpenCode, Pi) executing `skills/along-webdev/SKILL.md`.
   - Any natural-language verification request (in ANY human language) is translated directly by the harness LLM into deterministic `scenario.yaml` (using `along webdev schema` and optional live DOM inspection via `along webdev session`).
   - Bespoke regex/LLM modules inside WebDev (`scripts/alongkit/webdev/compiler.py`, `scripts/alongkit/webdev/local_llm.py`, `tests/test_webdev_local_llm.py`, and `along webdev nl`) violate separation of concerns and are removed cleanly. `checklist compile` returns deterministic scenario skeletons (`steps: []`) for the agent to populate.
2. **SSE-Safe `network_idle` vs Raw Playwright `networkidle`**:
   - Along Dashboard maintains an active Server-Sent Events connection (`/api/events`). Calling `page.wait_for_load_state("networkidle")` hangs until timeout whenever SSE or WebSockets are open.
   - Support BOTH `load_state: domcontentloaded | load | networkidle` (standard Playwright states) AND `network_idle: true | {idle_ms: 500, timeout_ms: 5000}` backed by `DiagnosticsHarvester` tracking active `request` / `requestfinished` / `requestfailed` events while excluding `eventsource` and `websocket` resource types and `network_noise` URLs.
3. **Web-First Auto-Retrying Assertions & Strict `eval.expect`**:
   - Align `assert_visible`, `assert_hidden`, and `assert_text` with Playwright best practices by polling up to `timeout_ms` (default 5000ms).
   - Replace the hardcoded 3-key check in `eval.expect` (`$`, `$.self`, `$.overflow`) with a general JSON-path resolver (`$`, `$.a.b`, `$[0].key`) that fails loudly on missing paths or mismatched values.
4. **Browser-Native Interactive Handoff (`wait_for_user` / `pause`)**:
   - Inject a Shadow-DOM-isolated floating HUD banner displaying the prompt message and a "Continue" button (optionally gated by `until_js` / `until_selector`), polling via Playwright until resolved or `timeout_ms` expires.
   - In unattended headless mode without `simulate_js`, fail fast with a clear error rather than hanging CI.

## Step-by-Step Execution Plan

### Step 1: Remove Redundant WebDev NL/LLM Modules & Update `along-webdev` Skill (`REQ-1`)
- **Files**:
  - Remove `scripts/alongkit/webdev/compiler.py`
  - Remove `scripts/alongkit/webdev/local_llm.py`
  - Remove `tests/test_webdev_local_llm.py`
  - Edit `scripts/alongkit/webdev/__init__.py`
  - Edit `scripts/alongkit/webdev/checklist.py`
  - Edit `scripts/along_webdev.py`
  - Edit `skills/along-webdev/SKILL.md`
  - Edit `tests/test_webdev_bootstrap.py` and `tests/test_webdev_interactive.py`
- **Changes**:
  - Delete `compiler.py`, `local_llm.py`, and `test_webdev_local_llm.py`; remove `nl` subcommand from `along_webdev.py` and `local_llm` from `webdev/__init__.py`.
  - Keep `checklist.py` purely structural (extracting `id`, `title`, `ac`, viewport/theme hints, and `.along/webdev.yaml` project defaults into `steps: []` skeletons).
  - Upgrade `skills/along-webdev/SKILL.md` with the concise Maestro-style YAML DSL reference, waiting rules, and language-agnostic workflow (natural language -> `along webdev session` / `scenario.yaml` -> `along webdev run`).

### Step 2: Engine Waiting, Scrolling, Auto-Retry Assertions & Interactive Handoff (`REQ-2`, `REQ-3`, `REQ-4`, `REQ-5`)
- **Files**:
  - `scripts/alongkit/webdev/capture.py`
  - `scripts/alongkit/webdev/steps.py`
  - `scripts/alongkit/webdev/runner.py`
  - `scripts/alongkit/webdev/schema.py`
- **Changes**:
  - Track in-flight non-streaming requests in `DiagnosticsHarvester` (`capture.py`) and implement `wait_for_network_idle(page, idle_ms=500, timeout_ms=5000)`.
  - Add `scroll` action to `steps.py` supporting target locator `scroll_into_view_if_needed()`, container/window `delta_x`/`delta_y`, and `to: "top" | "bottom"`.
  - Upgrade `wait_for` in `steps.py` to support:
    - `selector` / `locator` + `state` (`visible` default, `hidden`, `attached`, `detached`).
    - `js` / `expr` polling with full DOM access via `page.wait_for_function`.
    - `load_state` (`domcontentloaded`, `load`, `networkidle`).
    - `network_idle` (`True` or `{idle_ms, timeout_ms}`).
  - Upgrade `assert_visible`, `assert_hidden`, and `assert_text` to auto-wait via Playwright polling up to `timeout_ms` (default 5000ms); update `SimulatedLocator`/`SimulatedPage` in `runner.py`.
  - Fix `eval.expect` in `steps.py` to resolve arbitrary `$` / `$.a.b` paths and raise `AssertionError` on any mismatch or missing path.
  - Implement `wait_for_user` (alias `pause`) in `steps.py` with Shadow-DOM HUD overlay, optional `until_js` / `until_selector`, `simulate_js` support for automated testing, and headless fail-fast guard.
  - Document all step actions and properties in `SCENARIO_JSON_SCHEMA` (`schema.py`).

### Step 3: Dashboard Visual Test, Interactive Demo, Tests & Documentation (`REQ-6`)
- **Files**:
  - `tests/fixtures/webdev/dashboard-checklist.md`
  - `tests/fixtures/webdev/webdev-dashboard-test.yaml`
  - `tests/fixtures/webdev/run_dashboard_browser_test.py`
  - `tests/fixtures/webdev/demo_dashboard_interactive.py`
  - `tests/test_webdev_engine.py`
  - `tests/test_webdev_scenarios.py`
  - `docs/topic--webdev-verification.md`
  - `docs/topic--cli-reference.md`
- **Changes**:
  - Author `dashboard-checklist.md` (natural-language specification) and its skill-compiled `webdev-dashboard-test.yaml`, testing:
    1. Open Dashboard, wait for SSE-safe `network_idle` and header/overview render (zero fixed sleep timers).
    2. Click `Issues & Kanban` tab, wait for filter input, fill query, assert filtered result text, scroll list/window and verify scroll offset via JS `wait_for` condition.
    3. Click `Knowledge Base` tab, open article, scroll markdown body.
    4. Open `Search KB...` modal, type query, press `Escape`, verify modal hidden.
    5. Verify horizontal layout (`overflow == false`), `assert_no_console_errors`, `assert_no_failed_requests`, mobile `375x812` responsive check, and save screenshots to `testing/<session>/`.
  - Implement `tests/fixtures/webdev/demo_dashboard_interactive.py`: launches Dashboard + headed CfT browser, navigates to `Issues & Kanban`, invokes `wait_for_user` HUD banner asking the user to type a filter query or select an issue and click "Continue", reads back the DOM state chosen by the user, and captures a final screenshot (with `--simulate` mode for automated verification).
  - Run live CfT verification of both scripts against `along_dash.py --web`.
  - Add unit tests in `tests/test_webdev_engine.py` and `tests/test_webdev_scenarios.py`; update `docs/topic--webdev-verification.md` and `docs/topic--cli-reference.md`; run `along kb-sync` and `python .along/scripts/test.py`.

## Verification Policy
- **Automated Tests**: `python .along/scripts/test.py` (full hermetic suite).
- **Live Browser Verification**: `python tests/fixtures/webdev/run_dashboard_browser_test.py` and `python tests/fixtures/webdev/demo_dashboard_interactive.py --simulate`.
