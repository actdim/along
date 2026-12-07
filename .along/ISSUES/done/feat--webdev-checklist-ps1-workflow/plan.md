# Execution Plan: WebDev Dual-Mode HUD, Service Cleanup, Validator & Turnkey Folders

Execution Mode: Role-Based

Order in Roadmap: #2 (Depends on `#1: feat--universal-pipeline-orchestrator`)

## Goal

Build on `#1` (`along orchestrate pipeline` + `alongkit.envcfg`) to make `along webdev run` self-contained with selective service teardown in `finally:`, support interactive (`--headed`) + automated (`headless` or `--simulate`) dual-mode `wait_for_user` from a single `scenario.yaml`, provide `along webdev validate --strict` for deterministic pipeline gates, and move Dashboard browser scenarios out of `tests/fixtures/webdev/` into `tests/webdev/<slug>/`.

## Architecture & Invariants (Critical Guardrails)

1. **Selective `finally:` Service Teardown (`scripts/alongkit/webdev/runner.py`)**:
   - Before calling `services.serve_up(repo_root, service_names=req_services)`, snapshot `before_state = services.load_services_state(repo_root)` recording which services already had `state in ("running", "attached")` with a live PID (for `running`) or `attached == True`.
   - Wrap the entire check-execution body of `run_scenario()` in `try...finally:`.
   - In `finally:`, reload `after_state = services.load_services_state(repo_root)` and compute `newly_started = [name for name in req_services if after_state.get(name, {}).get("started_by_along") and not after_state.get(name, {}).get("attached") and name not in pre_running_names]`. Call `services.serve_down(repo_root, service_names=newly_started)` ONLY when `newly_started` is non-empty.
   - Catch `(RuntimeError, OSError, ValueError, KeyError)` around `serve_up()` and still execute the `finally:` teardown if service #1 started before service #2 failed readiness.

2. **Dual-Mode `wait_for_user` Truth Table & Hermetic Validation (`scripts/alongkit/webdev/steps.py`)**:
   - Signature updates: `run_scenario(..., simulate: bool = False)`, `execute_step(..., simulate: bool = False)`, `_execute_wait_for_user(..., headed: bool, simulate: bool = False)`.
   - Validate illegal flag combinations BEFORE the `ALONG_WEBDEV_HERMETIC == "1"` early-return so hermetic unit tests cannot mask validation bugs:
     - `if simulate and not simulate_js:` -> raise `ValueError("Step 'wait_for_user' with --simulate requires 'simulate_js' in step definition.")`
     - `if not headed and not simulate_js and mode != "stdin":` -> raise `RuntimeError("Step 'wait_for_user' requires --headed browser mode (or 'simulate_js' for automated tests); refusing to block an unattended headless run.")`
   - Execution branching (when not hermetic):
     - `run_simulated = bool(simulate_js) and (simulate or not headed)`
     - `headed=True, simulate=False`: ignores `simulate_js`, installs Shadow-DOM HUD, and waits for real human click on Continue (evaluating `until_js` / `until_selector` until confirmed or `timeout_ms`).
     - `headed=False, simulate=False` (with `simulate_js`): installs HUD, executes `simulate_js`, verifies `until_js`/`until_selector`, clicks Continue automatically (`simulated: True`).
     - `headed=True, simulate=True` (with `simulate_js`): runs the same automated `simulate_js` flow visibly in the headed browser (`simulated: True`).

3. **Playwright-Free Scenario Validator (`along webdev validate <scenario.yaml> [--strict] [--json]`)**:
   - Do NOT add `"validate"` to `_requires_playwright()` in `scripts/along_webdev.py`; validation must run purely on `ruamel.yaml` + `alongkit.envcfg` without bootstrapping Playwright.
   - `schema.validate_scenario_dict(data, strict: bool = False)`:
     - Base mode: validates `meta` (`issue`, `title`) and `checks` (`id`, `title`, valid structure).
     - `strict=True`: additionally requires every check without `not_run` to declare a non-empty `steps` list, calls `steps.validate_step(step)` on every step (verifying `resolve_step_action()` and required target/options), and enforces coordinate locator safety via `locators` (rejecting raw `{x, y}` coordinate targets unless `allow_coordinates: true` is explicitly set on the step).
   - Exit codes: `0` when valid, `1` when validation errors are found, `2` on missing file / YAML parse error. With `--json`, emit `{"valid": bool, "errors": [...], "checks_count": int}` on stdout.

## Steps

### Step 1: Service Auto-Teardown, Dual-Mode `wait_for_user`, Validator & Checklist Header (`REQ-1`, `REQ-2`, `REQ-3`)
1. Update `scripts/alongkit/webdev/runner.py` to snapshot pre-running/attached services before `serve_up()`, pass `simulate: bool = False` into `steps.execute_step()`, and tear down only run-started services in `finally:`.
2. Update `scripts/alongkit/webdev/steps.py` (`execute_step` and `_execute_wait_for_user`) implementing pre-hermetic flag validation and `run_simulated = bool(simulate_js) and (simulate or not headed)`.
3. Update `scripts/alongkit/webdev/schema.py`, `scripts/alongkit/webdev/checklist.py`, and `scripts/along_webdev.py`:
   - Add `--simulate` to `along webdev run`.
   - Add `along webdev validate <scenario> [--strict] [--json]` subcommand.
   - Prepend concise ASCII YAML header comments in `checklist.compile_checklist()` showing `along webdev validate <file> --strict` and `along webdev run <file>`.

### Step 2: Clean `tests/fixtures/webdev/` Split & Turnkey `tests/webdev/` Folders (`REQ-4`)
1. Remove the 4 misplaced Dashboard files from `tests/fixtures/webdev/`: `run_dashboard_browser_test.py`, `demo_dashboard_interactive.py`, `dashboard-checklist.md`, `webdev-dashboard-test.yaml` (keeping ONLY `good_service.py`, `fatal_service.py`, `crash_service.py`, `noise_service.py`).
2. Create `tests/webdev/dashboard-visual-smoke/`:
   - `checklist.md`: concise NL visual verification checklist for Along Dashboard.
   - `pipeline.yaml`: universal `stages:` pipeline using `${env:ALONG_OPENCODE_MODEL:-DeepSeek-A}` (`along webdev checklist compile` -> `agent` stage with `skills: [along-webdev]` and `output_file: "{out_scenario}"`, `extract: yaml`, `validate: "along webdev validate {out_scenario} --strict"`). Default `out_scenario` in `compile.ps1 -DryRun` / tests to an isolated path unless explicitly refreshing `scenario.yaml`.
   - `scenario.yaml`: deterministic runnable scenario targeting `${env:ALONG_WEBDEV_BASE_URL:-http://127.0.0.1:8765}` with `services: [dashboard]`.
   - `compile.ps1` (`-Runtime`, `-Model`, `-Effort`, `-OutFile`, `-DryRun`, `-Run`) and `run.ps1` (`-Headed`, `-Simulate`, `-Check`, `-KeepEvidence`), ASCII-clean and resolving `python scripts/along_exec.py` relative to repo root when global `along` is not on `PATH`.
3. Create `tests/webdev/dashboard-interactive-hud/`:
   - `scenario.yaml`: single `DEMO-1` dual-mode scenario with `wait_for_user` + `until_js` + `simulate_js` targeting `${env:ALONG_WEBDEV_BASE_URL:-http://127.0.0.1:8765}`.
   - `run.ps1`: supports `-Headless` and `-Simulate` (defaulting to `--headed` interactive human HUD wait; `-Headless` runs unattended via `simulate_js`; `-Simulate` runs `--headed --simulate`).

### Step 3: Skill, Documentation References & Automated Tests (`REQ-5`)
1. Update `skills/along-webdev/SKILL.md` and `docs/topic--webdev-verification.md` (specifically replacing the stale reference to `tests/fixtures/webdev/demo_dashboard_interactive.py` on line 74 with `tests/webdev/dashboard-interactive-hud/` and documenting `tests/webdev/dashboard-visual-smoke/`, `along webdev validate --strict`, `--simulate`, and `${env:VAR:-default}`). Run `python scripts/along_kb_sync.py`.
2. Expand `tests/test_webdev_engine.py`, `tests/test_webdev_interactive.py`, and `tests/test_webdev_scenarios.py`:
   - Verify `run_scenario()` tears down newly started services in `finally:` (including on step failure) while leaving pre-existing/attached services untouched.
   - Test `_execute_wait_for_user` across all 4 combinations (`headed=True/False` x `simulate=True/False`, with and without `simulate_js`) using a mock Playwright `Page` with `ALONG_WEBDEV_HERMETIC` unset so real branching executes.
   - Test `along webdev validate --strict [--json]` against valid scenarios, empty `steps`, unknown step actions, and unapproved `{x, y}` coordinates.
   - Assert `tests/fixtures/webdev/` contains ONLY the 4 mock service `.py` files and validate both `tests/webdev/*/scenario.yaml` files via `validate --strict` and hermetic `run_scenario()`.

## Verification Plan
- `python .along/scripts/test.py tests/test_webdev_engine.py tests/test_webdev_interactive.py tests/test_webdev_scenarios.py tests/test_webdev_services.py -q`
- `python scripts/along_webdev.py validate tests/webdev/dashboard-visual-smoke/scenario.yaml --strict`
- `python scripts/along_webdev.py validate tests/webdev/dashboard-interactive-hud/scenario.yaml --strict`
- `powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/compile.ps1 -DryRun`
- `powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-interactive-hud/run.ps1 -Headless`
- `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q`
