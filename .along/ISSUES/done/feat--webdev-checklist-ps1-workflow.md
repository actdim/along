---
protocol: along
protocol_version: "4.9.1"
slug: webdev-checklist-ps1-workflow
type: feat
status: done
completed: 2026-12-08
priority: high
created: 2026-12-06
updated: 2026-12-08
agent: antigravity
tags: [webdev, skills, powershell, yaml, checklist]
blocked_by: [feat--universal-pipeline-orchestrator]
related: [feat--webdev-dashboard-visual-testing, bug--webdev-hud-csp-and-viewport, feat--orchestrator-webdev-pipeline]
plan_status: approved
---

# Encapsulate MD checklist, pipeline YAML compilation, dual-mode interactive execution, and PowerShell WebDev workflow

## Problem

After universal `stages:` pipelines and `.env` interpolation land in `feat--universal-pipeline-orchestrator`, the WebDev layer still has four concrete gaps:
1. **Leaked background services in `along webdev run`**: `alongkit.webdev.runner.run_scenario()` calls `services.serve_up()` without stopping run-started services in `finally:`, forcing ad-hoc Python wrappers (`run_dashboard_browser_test.py`, `demo_dashboard_interactive.py`) just to call `serve down`.
2. **Interactive vs headless collision in `wait_for_user`**: In `scripts/alongkit/webdev/steps.py`, if a single `scenario.yaml` includes `wait_for_user.simulate_js`, `if simulate_js:` runs immediately even when `--headed` is passed, preventing one YAML scenario from waiting for a real human in `--headed` mode while auto-simulating in unattended headless mode.
3. **No strict deterministic scenario validator CLI**: Universal pipelines (`stages:`) need a domain validation command (`along webdev validate <scenario.yaml> --strict`) verifying compiled `steps`, known step actions, and coordinate rules before browser launch.
4. **Misplaced Dashboard scenarios in `tests/fixtures/webdev/`**: Real Dashboard scenarios (`dashboard-checklist.md`, `webdev-dashboard-test.yaml`) and Python wrappers (`demo_dashboard_interactive.py`, `run_dashboard_browser_test.py`) live alongside unit-test server mocks (`good_service.py`, `fatal_service.py`, `crash_service.py`, `noise_service.py`) instead of dedicated scenario folders under `tests/webdev/<slug>/`.

## Requirements

- REQ-1: `alongkit.webdev.runner.run_scenario()` MUST tear down in a `finally:` block only the services started by that run (`started_by_along == True` and not already running or attached before `serve_up()`), preserving pre-running or attached services.
- REQ-2: `alongkit.webdev.steps._execute_wait_for_user()`, `runner.run_scenario()`, and `along_webdev.py` (`--simulate`) MUST support dual-mode execution from a single `scenario.yaml`: when `headed=True` and `simulate=False`, `wait_for_user` MUST ignore `simulate_js` and wait for human HUD confirmation; when `headed=False` (and `simulate_js` is defined) or `simulate=True`, `wait_for_user` MUST run `simulate_js` automatically; when `headed=False` without `simulate_js` (and `mode != "stdin"`), it MUST fail fast with `RuntimeError`.
- REQ-3: `along_webdev.py` and `alongkit.webdev.schema` MUST expose `along webdev validate <scenario.yaml> [--strict] [--json]` validating JSON Schema, non-empty `steps` for runnable checks, `steps.resolve_step_action()`, and coordinate safety, and `checklist.compile_checklist()` MUST include helpful YAML header comments.
- REQ-4: `tests/fixtures/webdev/` MUST retain ONLY the 4 unit-test mock servers (`good_service.py`, `fatal_service.py`, `crash_service.py`, `noise_service.py`), while removing `run_dashboard_browser_test.py`, `demo_dashboard_interactive.py`, `dashboard-checklist.md`, and `webdev-dashboard-test.yaml` into two clean folders under `tests/webdev/`:
  - `tests/webdev/dashboard-visual-smoke/`: full universal `pipeline.yaml` (`checklist.md` -> `along orchestrate pipeline pipeline.yaml` -> `scenario.yaml` -> `along webdev validate --strict`), plus `compile.ps1` and `run.ps1`.
  - `tests/webdev/dashboard-interactive-hud/`: standalone dual-mode `scenario.yaml` (no NL compilation step) + `run.ps1` supporting interactive `--headed` wait and unattended `-Headless` execution via `simulate_js`.
- REQ-5: `skills/along-webdev/SKILL.md`, `docs/topic--webdev-verification.md`, and automated tests (`test_webdev_engine.py`, `test_webdev_interactive.py`, `test_webdev_scenarios.py`) MUST reflect and verify all behaviors cleanly.

## Acceptance Criteria

- [x] `run_scenario()` stops services it started in `finally:` while preserving pre-running services.
- [x] Single `scenario.yaml` with `wait_for_user.simulate_js` waits for real human input in `--headed`, auto-simulates in headless mode, and auto-simulates visibly with `--headed --simulate`.
- [x] `along webdev validate --strict` catches empty `steps`, invalid actions, and missing `allow_coordinates: true`.
- [x] `tests/fixtures/webdev/` contains only the 4 mock service scripts; `tests/webdev/dashboard-visual-smoke/` and `tests/webdev/dashboard-interactive-hud/` provide complete scenario folders and `.ps1` launchers using the universal pipeline orchestrator (`pipeline.yaml`).
- [x] Updated docs, targeted tests, PowerShell dry-run / headless runs, and full test suite pass.
