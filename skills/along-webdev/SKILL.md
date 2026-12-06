---
name: along-webdev
description: Self-contained web development and browser execution substrate for Playwright verification, exploratory sessions, interactive human-in-the-loop handoffs, and visual proof.
---

# Along WebDev (`/along-webdev`)

Provider-agnostic browser execution substrate for web development verification, exploratory interactive sessions, human-in-the-loop browser workflows, and deterministic visual regression proof.

---

## Natural-Language to Scenario Workflow (Harness-First, Any Language)

`along-webdev` relies on the active LLM agent harness (Claude Code, Antigravity, Codex, Cursor, OpenCode, Pi) to translate natural-language requirements written in **any human language** directly into deterministic YAML scenarios:

1. **Inspect Schema & Services**: Read `.along/webdev.yaml` (or `.along/webdev.json`) and run `along webdev schema` if needed.
2. **Explore Live UI (when selectors/routes are unknown)**:
   - Start persistent session: `along webdev session start --issue <slug>`
   - Inspect DOM / navigate interactively via `along webdev session step`
   - Export recorded transcript: `along webdev session save --as <scenario.yaml>`
3. **Scaffold from Markdown Checklists (optional)**:
   - Run `along webdev checklist compile <file|issue>` to generate check skeletons (`id`, `title`, `ac`, viewport/theme matrix), then populate `steps` semantically.
4. **Execute Deterministically (Zero LLM Tokens on Re-runs)**:
   - Headless CI/regression: `along webdev run <scenario.yaml> [--issue <slug>] [--keep-evidence <dir>]`
   - Visible / interactive browser: `along webdev run <scenario.yaml> --headed`

---

## Declarative Step DSL Reference (Concise Shorthand & Canonical Forms)

Every step in `checks[*].steps` supports either concise YAML shorthand (`- click: ...`) or explicit `action:` (`- {action: click, selector: ...}`).

### 1. Locators
String or structured semantic locator:
- `"text=Issues & Kanban"`, `"label=Email"`, `"placeholder=Filter issues..."`, `"test_id=submit-btn"`, or CSS `"input[type='text']"`
- `{role: tab, name: "Issues & Kanban", exact: true}`, `{text: "Overview"}`, `{placeholder: "Search..."}`, `{css: ".markdown-body"}`

### 2. Navigation, Actions & Scrolling
```yaml
- goto: "http://127.0.0.1:8765/"
- click: {role: tab, name: "Issues & Kanban"}
- dblclick: "text=Item"
- hover: {role: button, name: "Menu"}
- fill: {placeholder: "Filter issues...", value: "webdev"}
- type: {selector: "input.search", value: "gate", delay: 20}
- press: "Escape"                    # or {press: "ArrowDown", repeat: 3}
- scroll: {to: "text=Footer"}        # scroll element into view
- scroll: {delta_y: 400}             # wheel/window scroll (or container selector: ".list")
- scroll: {position: "bottom", selector: ".panel"}  # top | bottom
- viewport: "mobile-375x812"
- screenshot: "testing/step1.png"
```

### 3. Waiting & Synchronization (Never Use Fixed Sleeps for Async UI)
- **DOM Element Polling (`visible` | `hidden` | `attached` | `detached`)**:
  ```yaml
  - wait_for: {selector: {role: dialog}, state: "visible", timeout_ms: 5000}
  - wait_for: {selector: ".loading-spinner", state: "hidden", timeout_ms: 5000}
  ```
- **JS Condition Polling with Full DOM Access (`page.wait_for_function`)**:
  ```yaml
  - wait_for:
      js: "() => document.querySelectorAll('[role=tab]').length >= 5"
      timeout_ms: 5000
  ```
- **SSE/WebSocket-Safe Network Idle (Recommended for SPAs with SSE `/api/events` or HMR)**:
  Waits until in-flight `fetch`/`xhr`/`document` requests settle to 0 for `idle_ms` while ignoring persistent `eventsource`/`websocket` streams:
  ```yaml
  - wait_for: {network_idle: true, idle_ms: 300, timeout_ms: 8000}
  ```
- **Playwright Document Load State**:
  ```yaml
  - wait_for: {load_state: "domcontentloaded"}   # domcontentloaded | load | networkidle
  ```
  *(Note: avoid `load_state: networkidle` on pages with permanent SSE/WebSocket streams; use `network_idle: true` instead.)*

### 4. Auto-Retrying Web-First Assertions & JS Evaluation
`assert_visible`, `assert_hidden`, and `assert_text` automatically poll up to `timeout_ms` (default `5000`):
```yaml
- assert_visible: {role: heading, name: "Along"}
- assert_hidden: {role: dialog}
- assert_text: {selector: "main", contains: "webdev-dashboard-visual-testing", timeout_ms: 5000}
- eval:
    expr: "() => ({ overflow: document.documentElement.scrollWidth > window.innerWidth, scrollY: window.scrollY })"
    expect:
      $.overflow: false
- assert_no_console_errors: true
- assert_no_failed_requests: true
```

### 5. Interactive Human-in-the-Loop Execution (`wait_for_user` / `pause`)
Pauses a `--headed` run, renders an isolated Shadow-DOM HUD prompt banner in the browser with a **Continue** button, optionally enforces a `until_js` / `until_selector` condition before continuing, and resumes the scenario after user action:
```yaml
- wait_for_user:
    message: "Type a filter query in 'Filter issues...' and click Continue"
    until_js: "() => (document.querySelector('input[placeholder=\"Filter issues...\"]')?.value || '').trim().length > 0"
    timeout_ms: 120000
```
*(In headless unattended runs without `simulate_js`, `wait_for_user` fails fast instead of hanging CI.)*

---

## CLI Quick Reference

```bash
# Manage declared services (.along/webdev.yaml)
along webdev serve up
along webdev serve status
along webdev serve down

# Interactive exploratory daemon
along webdev session start --issue <slug> [--headed]
along webdev session step --step '{"goto": "http://127.0.0.1:8765/"}'
along webdev session save --as scenario.yaml
along webdev session stop

# Run scenario (headless or headed interactive)
along webdev run scenario.yaml [--headed] [--keep-evidence testing/run1] [--file-failures]

# Quick route screenshot
along webdev shot --url http://127.0.0.1:8765/ --out proof.png
```

---

## Safety Guidelines

- **Zero Real Passwords**: Never type or submit real passwords or production tokens. Use declared `test_credentials` or dev login bypass routes.
- **Self-Ignoring Artifacts**: Default artifacts go to `.along/artifacts/webdev/` (auto-gitignored).
