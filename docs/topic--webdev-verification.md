---
protocol: along
protocol_version: "4.9.1"
slug: webdev-verification
title: WebDev & Browser Execution Substrate
type: reference
curated: true
created: 2026-11-21
updated: 2026-12-08
tags: [webdev, browser, playwright, cft, verification, testing, runner, interactive, orchestrator]
---

# WebDev & Browser Execution Substrate

The Along WebDev substrate provides a self-contained, provider-agnostic browser execution environment for automated UI verification, exploratory agent sessions, interactive human-in-the-loop workflows, and visual proof capture.

---

## 1. Architecture Overview

Natural-language verification instructions (in any human language) are translated into deterministic YAML scenarios by the active LLM agent harness via the `along-webdev` skill (`skills/along-webdev/SKILL.md`), keeping the execution engine free of language-specific regexes or per-skill LLM clients.

The engine is organized into modular layers:
- **Runtime & CfT Manager (`cft.py`, `browser.py`)**: Provisions isolated Python Playwright dependencies and portable Chrome for Testing (CfT) binaries without requiring global installs or harness-specific browser tools.
- **Services Lifecycle (`services.py`, `config.py`)**: Spawns, monitors, and terminates background dev servers and mock backends with HTTP/port readiness probes and secret redaction.
- **Engine, Waiting & Probes (`session.py`, `locators.py`, `steps.py`, `capture.py`, `probes.js`)**: Executes semantic actions (`click`, `fill`, `press`, `scroll`), Playwright DOM/JS/load-state/SSE-safe `network_idle` waits, auto-retrying web-first assertions, Shadow-DOM interactive `wait_for_user` handoffs, and in-page geometry probes (`above`, `covered_by`, `overflow_x`).
- **Interactive Session Daemon (`daemon.py`)**: Runs a persistent browser behind a local token-authenticated HTTP service on `127.0.0.1`, recording exploratory steps into reusable scenario transcripts.
- **Checklist Skeleton Extractor (`checklist.py`)**: Extracts Markdown verification checklists from files or issue descriptions into declarative scenario skeletons (`id`, `title`, `ac`, viewport/theme matrix) for the harness agent to populate.
- **Scenario Runner & Failure Filing (`runner.py`, `evidence.py`, `results.py`, `failures.py`)**: Expands checks across viewport and theme matrices, resolves Docker Compose `${VAR:-default}` expressions via `envcfg`, tears down only run-started services in `finally:` while preserving pre-running/attached services, writes deterministic evidence to self-ignoring `.along/artifacts/webdev/`, updates issue verification tables, and auto-files reproducible bug tickets on failures.
- **Playwright-Free Scenario Validator (`schema.py`)**: Validates scenario YAML/JSON structure, non-empty `steps` lists, known step actions, and coordinate safety (`allow_coordinates: true`) via `along webdev validate --strict` without bootstrapping Playwright.
- **Model Context Protocol (MCP) Server (`mcp_server.py`)**: Exposes stdio MCP tools mapping 1:1 to CLI verbs.

---

## 2. Configuration (`.along/webdev.yaml` or `.along/webdev.json`)

Declare application services, viewports, origins, and noise filters:

```yaml
services:
  dashboard:
    command: uv run --project . python scripts/along_dash.py --web --no-browser --port 8765
    probe:
      http:
        url: http://127.0.0.1:8765/
        timeout: 30
defaults:
  origins:
    - http://127.0.0.1:8765
    - http://localhost:8765
  viewport: desktop-1440x900
  theme: light
```

---

## 3. Declarative Step DSL & Synchronization Best Practices

Steps in `checks[*].steps` accept concise Maestro-style YAML keys (`- click: ...`) or explicit `{action: ...}` objects:

1. **Navigation & Actions**:
   - `goto` / `navigate`: URL navigation with optional `wait_until`.
   - `click`, `dblclick`, `hover`, `fill`, `type`, `press`, `upload`, `viewport`, `screenshot`.
   - `scroll` / `scroll_into_view`: scroll to element (`scroll: {to: "text=Footer"}`), scroll container/window to `"top"` or `"bottom"` (`scroll: "top"`), or wheel/container offset (`scroll: {delta_y: 400}`).
2. **Synchronization (`wait_for`) - Zero Fixed Sleeps**:
   - **DOM Element State Polling**: `wait_for: {selector: {role: dialog}, state: visible, timeout_ms: 5000}` (`visible` | `hidden` | `attached` | `detached`).
   - **JS Condition Polling (`page.wait_for_function`)**: `wait_for: {js: "() => document.querySelectorAll('[role=tab]').length >= 5", timeout_ms: 5000}`.
   - **SSE/WebSocket-Safe Network Idle (`network_idle: true`)**: Tracks active `fetch`/`xhr`/`document` requests in `DiagnosticsHarvester` while ignoring persistent `eventsource` (SSE `/api/events`) and `websocket` streams that cause raw Playwright `load_state: networkidle` to time out.
   - **Document Load State**: `wait_for: {load_state: domcontentloaded}` (`domcontentloaded` | `load` | `networkidle`).
3. **Auto-Retrying Assertions & Strict `eval.expect`**:
   - `assert_visible`, `assert_hidden`, and `assert_text` automatically poll up to `timeout_ms` (default `5000`).
   - `eval` evaluates JS and validates arbitrary JSON-path expectations (`$`, `$.overflow`, `$.items[0].id`), failing loudly on missing keys or mismatched values.
   - `assert_no_console_errors` and `assert_no_failed_requests` inspect harvested diagnostics filtered against configured noise patterns.
4. **Dual-Mode Interactive Execution (`wait_for_user` / `pause`) & `EXIT_NEEDS_INPUT` (`3`)**:
   - In `--headed` runs (without `--simulate` and outside `ALONG_PROFILE=autonomous`), ignores `simulate_js` and injects an isolated Shadow-DOM HUD prompt banner with a **Continue** button and optional `until_js` / `until_selector` completion guard (`tests/webdev/dashboard-interactive-hud/`).
   - In unattended headless runs (when `simulate_js` is provided) or `--headed --simulate` runs, executes `simulate_js`, verifies `until_js` / `until_selector`, and clicks Continue automatically.
   - When `not headed` without `simulate_js` (and `mode != "stdin"`), or under `ALONG_PROFILE=autonomous` without `simulate_js`, `_execute_wait_for_user()` raises `WebdevNeedsInputError(RuntimeError)`. `runner.run_scenario()` records check status `"NEEDS_INPUT"`, emits `{"status": "needs-input", "reason": "wait_for_user", "check_id": "<id>", "step_index": N, "message": "..."}` in `along webdev run --json`, and returns exit code `EXIT_NEEDS_INPUT` (`3`), distinct from `0` (PASS), `1` (FAIL), and `2` (usage/schema error). Raises `ValueError` when `--simulate` is passed without `simulate_js`.

### Turnkey Dashboard Scenarios & Shipped Orchestrator Pipeline (`tests/webdev/`)
- **Shipped Pipeline Template (`webdev-verify` / `webdev-compile-and-verify`)**: Run `along orchestrate pipeline webdev-verify --set input=<checklist.md> --set out=<scenario.yaml> [--issue <slug>]` (defined in `alongkit.orchestration_profiles.BUILTIN_PIPELINES`) to compile a checklist via `along webdev checklist compile`, synthesize strict YAML via `along-webdev`, and execute `along webdev run --json` with bounded `on_fail` rework on exit `1` and checkpointed pause (`status: "needs-input"`, exit `3`) when `interactive: true` hits `EXIT_NEEDS_INPUT` outside autonomous mode.
- **`tests/webdev/dashboard-visual-smoke/`**: Full Markdown checklist (`checklist.md`) compiled by the universal `stages:` pipeline (`pipeline.yaml` -> `along webdev checklist compile` -> agent synthesis -> `along webdev validate --strict`) with deterministic `scenario.yaml`, `compile.ps1`, and `run.ps1`.
- **`tests/webdev/dashboard-interactive-hud/`**: Standalone dual-mode `DEMO-1` scenario (`scenario.yaml` + `run.ps1`) supporting interactive `--headed` human HUD wait by default, `-Headless` automated `simulate_js` execution, and `-Simulate` visible simulation.
- Scenario files support Docker Compose `${VAR:-default}` interpolation (for example `${ALONG_WEBDEV_BASE_URL:-http://127.0.0.1:8765}`) resolved via `.along/.env`, `~/.along/.env`, and environment variables (repository root `.env` is no longer read); JS step fields (`eval`, `expr`, `wait_for.{js,expr,function}`) are preserved verbatim via `SCENARIO_PRESERVE_PATHS`. In `.along/webdev.yaml` (or `.along/config.yaml` under `webdev:`), `services.*.env` is preserved raw for masking while `services.*.command`, `services.*.cwd`, and probe URLs are interpolated (write `$${VAR}` for a literal shell variable).

---

## 4. CLI Commands Reference

### Service Management
- `along webdev serve up [services...]`: Start declared services and wait for readiness probes.
- `along webdev serve status`: Inspect running services and health status.
- `along webdev serve logs [services...] [--tail N] [--grep REGEX]`: Harvest log excerpts.
- `along webdev serve down [services...]`: Gracefully terminate spawned service process trees.

### Interactive Exploratory Sessions
- `along webdev session start [--issue SLUG] [--headed]`: Launch daemon and persistent browser session.
- `along webdev session step --step '<json-or-yaml>'`: Execute single exploratory step.
- `along webdev session batch --batch '<json-or-yaml>'`: Execute multiple steps sequentially.
- `along webdev session save --as <scenario.yaml>`: Save recorded transcript as a reusable scenario.
- `along webdev session status`: Check daemon health and recorded step count.
- `along webdev session stop`: Terminate browser and daemon.

### Scenario Execution & Verification
- `along webdev validate <scenario.yaml> [--strict] [--json]`: Validate scenario YAML/JSON without launching Playwright (`--strict` enforces non-empty `steps`, valid step actions, and `allow_coordinates: true` for coordinate clicks).
- `along webdev run <scenario.yaml> [--issue SLUG] [--check ID] [--headed] [--simulate] [--keep-evidence DIR] [--file-failures] [--json]`: Run verification checks (automatically tearing down services started by that run in `finally:`; exits `0` on PASS, `1` on FAIL, `2` on invalid scenario/usage, `3` on `NEEDS_INPUT`).
- `along webdev shot --url <url> --out <path> [--viewport VP] [--theme light|dark]`: Capture quick visual proof.
- `along webdev checklist compile <file|slug> [--issue SLUG] [--out <scenario.yaml>]`: Extract checklist skeleton with validation/run YAML header comments.
- `along webdev schema`: Print declarative scenario JSON Schema.
- `along webdev limits`: Display declared unverifiable surfaces and emulation substitutes.
- `along webdev mcp`: Run stdio MCP server for agent integration.

---

## 5. Verification Policy & Wrap Gate

When an issue declares `webdev` in its `verify.checks` policy:
```yaml
verify:
  tests: required
  checks: [webdev]
```

The wrap gate (`along wrap`) enforces:
1. The issue must contain a valid `## Browser Verification Results` section.
2. All executed checks must report `PASS` (or `NOT RUN` with an approved `platform-limit:<name>` reason).
3. Any check with `FAIL` or unreasoned `NOT RUN` blocks issue wrap unless `--force-reason` is explicitly supplied.
