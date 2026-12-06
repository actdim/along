---
protocol: along
protocol_version: "4.9.1"
slug: webdev-checklist-ps1-workflow
type: feat
status: in-progress
priority: medium
created: 2026-12-06
updated: 2026-12-06
agent: antigravity
tags: [webdev, orchestrator, skills, powershell, yaml, checklist]
blocked_by: []
related: [feat--webdev-dashboard-visual-testing, bug--webdev-hud-csp-and-viewport, feat--orchestrator-webdev-pipeline]
plan_status: needs-approval
---

# Encapsulate MD checklist, orchestrated YAML compilation, and PowerShell WebDev workflow

## Problem

Currently, building and running declarative WebDev scenarios lacks a clean, two-loop folder workflow (`MD -> orchestrated YAML compilation` and `YAML -> direct execution`):
1. **No CLI/orchestrator compilation path (`MD -> YAML`)**: `alongkit.orchestration_profiles` and `alongkit.orchestrator` (`along orchestrate`) only support the fixed 4-role issue loop (`scout`, `architect`, `implementer`, `reviewer`), while `BaseRunner.resolve_active_issue()` fails if invoked standalone without an in-progress `.along/ISSUES/` ticket. There is no `orchestrator.yaml` config or `along orchestrate webdev` command to take a `checklist.md`, build the deterministic skeleton (`checklist compile`), invoke a configured CLI harness (`claude-code`, `codex`, `opencode`, `dsh`, `generic`) with `/along-webdev` rules, validate all steps against `webdev.schema` + `KNOWN_STEP_ACTIONS`, and write a ready `scenario.yaml`.
2. **Leaked background services in `along webdev run`**: `alongkit.webdev.runner.run_scenario()` calls `services.serve_up()` without stopping run-started services in a `finally:` block, forcing ad-hoc Python wrapper scripts (`run_dashboard_browser_test.py`, `demo_dashboard_interactive.py`) just to call `serve down`.
3. **Hardcoded Python scenario builder & missing folder conventions**: `demo_dashboard_interactive.py` builds its scenario dict in Python instead of using a static `scenario.yaml` on disk, `checklist.py` writes bare YAML without next-step header comments, and `skills/along-webdev/SKILL.md` does not standardize the turnkey folder layout (`checklist.md`, `orchestrator.yaml`, `compile.ps1`, `scenario.yaml`, `run.ps1`).

## Requirements

- REQ-1: `alongkit.webdev.runner.run_scenario()` MUST tear down in a `finally:` block only the services started by that run (`started_by_along == True` and not already running or attached before `serve_up()`), preserving pre-running services.
- REQ-2: `alongkit.webdev.checklist.compile_checklist()` MUST preserve deterministic skeleton compilation (`steps: []`) and emit concise YAML header comments naming the source checklist, schema/skill guidance, and direct `along webdev run` CLI command when writing an output file.
- REQ-3: `alongkit.orchestration_profiles` MUST validate and resolve a `webdev` compiler stage configuration (`runtime`, optional `model`, `timeout`, `max_retries`, `args`, `context_files`) in both named `.along/orchestration/<profile>.yaml` profiles and standalone `--config <orchestrator.yaml>` files without requiring the 4 code roles when `webdev` is present.
- REQ-4: `alongkit.runner.base.BaseRunner` MUST support `allow_adhoc: bool = False` so orchestrated WebDev compilation can execute standalone outside an active `.along/ISSUES/` session without raising or creating stray `.along/.session/` directories.
- REQ-5: `alongkit.orchestrator` and `alongkit.commands.orchestrator` (`along orchestrate webdev <checklist.md> --out <scenario.yaml> [--config <file>|--profile <name>] [--runtime <rt>] [--model <m>] [--run] [--headed] [--dry-run]`) MUST compile `checklist.md` into a deterministic skeleton, invoke the configured harness adapter to populate `checks[*].steps`, merge onto the skeleton metadata, validate both `webdev.schema` and `steps.resolve_step_action()` (with bounded retries on validation errors), write `scenario.yaml`, and optionally execute `along webdev run`.
- REQ-6: `skills/along-webdev/SKILL.md` and `docs/topic--webdev-verification.md` MUST document the two-loop folder workflow (`checklist.md` + `orchestrator.yaml` + `compile.ps1` -> `scenario.yaml` + `run.ps1`).
- REQ-7: `tests/fixtures/webdev/` MUST replace `run_dashboard_browser_test.py`, `demo_dashboard_interactive.py`, `dashboard-checklist.md`, and `webdev-dashboard-test.yaml` with two complete folder demos (`tests/fixtures/webdev/demos/visual-smoke/` and `tests/fixtures/webdev/demos/interactive-hud/`), each containing `checklist.md`, `orchestrator.yaml`, `compile.ps1`, static `scenario.yaml`, and `run.ps1`.

## Acceptance Criteria

- [ ] `run_scenario()` stops services it started in `finally:` while preserving pre-running or attached services.
- [ ] `along orchestrate webdev <checklist.md> --out <scenario.yaml> --config <orchestrator.yaml>` supports `--dry-run` and headless/mocked runner execution across `ORCHESTRATOR_RUNTIMES`, enforces schema + step-action validation with retry feedback, and leaves `.along/.session/` clean when run standalone.
- [ ] `tests/fixtures/webdev/demos/visual-smoke/` and `tests/fixtures/webdev/demos/interactive-hud/` each contain `checklist.md`, `orchestrator.yaml`, `compile.ps1`, `scenario.yaml`, and `run.ps1`, and legacy Python wrappers (`run_dashboard_browser_test.py`, `demo_dashboard_interactive.py`) are removed.
- [ ] `skills/along-webdev/SKILL.md` and `docs/topic--webdev-verification.md` document the two-loop workflow and CLI commands.
- [ ] Hermetic unit tests (`test_webdev_*.py`, `test_orchestrator*.py`) and PowerShell dry-run / simulated execution of the demo scripts pass.
