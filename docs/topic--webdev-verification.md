---
protocol: along
protocol_version: "4.9.1"
slug: webdev-verification
title: WebDev & Browser Execution Substrate
type: reference
curated: true
created: 2026-11-21
updated: 2026-12-06
tags: [webdev, browser, playwright, cft, verification, testing, runner, interactive]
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
- **Scenario Runner & Failure Filing (`runner.py`, `evidence.py`, `results.py`, `failures.py`)**: Expands checks across viewport and theme matrices, writes deterministic evidence to self-ignoring `.along/artifacts/webdev/`, updates issue verification tables, and auto-files reproducible bug tickets on failures.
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
4. **Interactive Human-in-the-Loop Mode (`wait_for_user` / `pause`)**:
   - In `--headed` runs, injects an isolated Shadow-DOM HUD prompt banner with a **Continue** button and optional `until_js` / `until_selector` completion guard (`tests/fixtures/webdev/demo_dashboard_interactive.py`).
   - Fails fast in unattended headless runs unless `simulate_js` is provided for automated verification.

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
- `along webdev run <scenario.yaml> [--issue SLUG] [--check ID] [--headed] [--keep-evidence DIR] [--file-failures]`: Run verification checks.
- `along webdev shot --url <url> --out <path> [--viewport VP] [--theme light|dark]`: Capture quick visual proof.
- `along webdev checklist compile <file|slug> [--out <scenario.yaml>]`: Extract checklist skeleton.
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
