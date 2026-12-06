---
protocol: along
protocol_version: "4.9.1"
slug: webdev-dashboard-visual-testing
type: feat
status: done
completed: 2026-12-06
priority: high
created: 2026-12-05
updated: 2026-12-06
agent: antigravity
tags: [webdev, dashboard, playwright, interactive, skill-dsl]
blocked_by: []
related: []
plan_status: approved
---

# WebDev waiting primitives, scroll, interactive handoff, and NL Dashboard visual test

## Problem & Audit Findings

While `alongkit.webdev` already has Chrome for Testing provisioning, service lifecycle (`webdev.yaml`), declarative scenario execution, interactive HTTP session daemon, and a minimal smoke YAML (`tests/fixtures/webdev/webdev-dashboard-test.yaml`), an audit against Playwright/Puppeteer standards, modern declarative runners (Maestro), and Along's harness-first skill architecture revealed six concrete defects and architectural mistakes:

1. **Misplaced regex/local-LLM compiler inside WebDev (`compiler.py`, `local_llm.py`)**: `alongkit.webdev` contains a bespoke regex template parser (`NLScenarioCompiler`) and WebDev-only `LocalInferenceClient` (`along webdev nl`). In Along's architecture, natural language (in ANY human language) is translated into deterministic `webdev` steps by the active LLM agent harness via the `along-webdev` skill (`SKILL.md`), never by language-specific regexes or per-skill LLM clients. These redundant modules must be removed.
2. **Missing `scroll` action**: `KNOWN_STEP_ACTIONS` in `scripts/alongkit/webdev/steps.py` has no `scroll` or `scroll_into_view` action; scrolling requires raw `eval` JS.
3. **Non-polling synchronous assertions**: `assert_visible`, `assert_hidden`, and `assert_text` invoke `loc.is_visible()` / `loc.inner_text()` once without auto-waiting/polling, forcing authors to insert brittle fixed `wait_for: {timeout_ms: 1500}` sleeps on async SPA renders.
4. **Incomplete `wait_for` conditions & SSE `networkidle` trap**: `wait_for` lacks DOM element state (`attached`, `detached`, `visible`, `hidden`), JS predicate polling (`page.wait_for_function` with DOM access), Playwright load states (`domcontentloaded`, `load`, `networkidle`), and SSE-safe `network_idle` tracking (critical because Along Dashboard keeps a persistent `/api/events` SSE stream open, causing raw Playwright `networkidle` to hang until timeout).
5. **Silent false-positive bug in `eval.expect`**: `steps.py` checks only `$`, `$.self`, and `$.overflow`, silently ignoring any other `$.<field>` assertion without raising an error.
6. **Missing interactive human-in-the-loop step**: There is no `wait_for_user` / `pause` action allowing a headed scenario or demo script to perform automated steps, prompt the user via an in-page floating HUD banner, wait for user input/interaction in the live page, and resume automated verification.

## Requirements

- REQ-1: Remove bespoke `scripts/alongkit/webdev/compiler.py`, `scripts/alongkit/webdev/local_llm.py`, `tests/test_webdev_local_llm.py`, and the `nl` subcommand from `scripts/along_webdev.py` (keeping `checklist.py` strictly as a deterministic Markdown checklist-to-skeleton extractor without regex step guessing), and update `skills/along-webdev/SKILL.md` so any integrated LLM harness translates natural-language checks (in any language) directly into `scenario.yaml`.
- REQ-2: `alongkit.webdev.steps` MUST support declarative `scroll` (`to` locator `scroll_into_view_if_needed`, `delta_x`/`delta_y` wheel/window scroll, or `position: top|bottom` on page or scrollable container) with concise shorthand syntax.
- REQ-3: `alongkit.webdev.steps` `wait_for` MUST support Playwright DOM element polling (`selector`/`locator` + `state: visible|hidden|attached|detached`), JS predicate polling with DOM access (`js`/`expr` via `page.wait_for_function`), load states (`load_state: domcontentloaded|load|networkidle`), and SSE/WebSocket-safe `network_idle` (tracking in-flight XHR/fetch/document requests in `DiagnosticsHarvester` while ignoring `eventsource`/`websocket` and configured noise patterns).
- REQ-4: `assert_visible`, `assert_hidden`, and `assert_text` MUST auto-wait via Playwright polling up to configurable `timeout_ms` (default 5000ms) instead of single-frame checks, and `eval.expect` MUST resolve arbitrary `$.path` expressions and fail loudly on any unmatched path or value mismatch.
- REQ-5: `alongkit.webdev.steps` MUST support interactive human-in-the-loop execution (`wait_for_user` / `pause`) that in headed/interactive mode displays an in-page Shadow-DOM HUD prompt (with a Continue button and optional target DOM condition, plus terminal fallback) and fails fast with a clear message in unattended headless runs unless `simulate_js` is provided for automated tests.
- REQ-6: Repository MUST include (a) a comprehensive Along Dashboard visual verification scenario (`tests/fixtures/webdev/webdev-dashboard-test.yaml`) derived via the `along-webdev` skill from natural-language requirements (`Overview`, `Issues & Kanban` filter + scroll, `Knowledge Base` article scroll, `SearchModal`, layout/console/network checks, zero fixed sleep hacks) and (b) a runnable headed interactive demo script (`tests/fixtures/webdev/demo_dashboard_interactive.py`) where `webdev` navigates Dashboard, pauses for real user input in the browser, and verifies the resulting UI state after user resume.

## Acceptance Criteria

- [x] Redundant `webdev/compiler.py`, `webdev/local_llm.py`, `test_webdev_local_llm.py`, and `along webdev nl` are removed cleanly; `skills/along-webdev/SKILL.md` documents the complete language-agnostic skill-to-YAML workflow and DSL.
- [x] `scroll`, enhanced `wait_for` (DOM state, JS predicate, load state, SSE-safe `network_idle`), auto-retrying assertions, general `eval.expect` path matching, and `wait_for_user` are implemented in `alongkit.webdev` and schema-documented.
- [x] Along Dashboard visual test runs end-to-end against real CfT + `along_dash.py --web` (clicks, tab switches, input filtering, scrolling, DOM/JS/network-idle waits, screenshots) with 0 fixed sleep steps and 0 console/network errors.
- [x] Interactive demo script (`wait_for_user` in headed browser) is implemented, documented, and verified (both interactive resume flow and hermetic/simulated test coverage).
- [x] `docs/topic--webdev-verification.md` and `docs/topic--cli-reference.md` are updated and synced.
- [x] Automated test suite (`python .along/scripts/test.py`) passes cleanly.
