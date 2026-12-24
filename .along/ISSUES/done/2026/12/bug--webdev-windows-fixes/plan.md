# Plan: Fix `along webdev` Windows Bugs and Add Dashboard Browser Test Example

Execution Mode: Direct
Verify Policy: required

## Summary

Fix all five reported `along webdev` defects (plus two related runner defects uncovered during diagnosis: `shot` origin-guard/output-path handling and `nl --run` namespace mismatch), add hermetic unit tests for every fix, add `testing/` to `.gitignore`, and deliver a working Along dashboard browser test example that captures per-session screenshots into `testing/<session-id>/`.

## Planned Changes

### 1. Auto-bootstrap Playwright runtime and fix `shot` / `nl --run` (`REQ-1`, `REQ-2`)
- `scripts/along_webdev.py`:
  - Define `WEBDEV_RUNTIME_DEPS = ("ruamel.yaml>=0.18", "playwright>=1.40.0")` and `WEBDEV_RUNTIME_MODULES = ("ruamel.yaml", "playwright")`.
  - Add helper `_ensure_webdev_runtime(args)` that calls `bootstrap.ensure_runtime("webdev", WEBDEV_RUNTIME_DEPS, WEBDEV_RUNTIME_MODULES)` for Playwright-dependent commands (`run`, `shot`, `session` when `action in ("start", "_worker")`, `nl` when `--run`, `mcp`), skipped when `ALONG_WEBDEV_HERMETIC=1`.
  - Fix `handle_nl_cli` `--run` branch to construct a complete `argparse.Namespace` matching `runner.handle_run_cli` (`scenario`, `issue`, `check`, `matrix`, `headed`, `file_failures`, `keep_evidence`, `json`).
- `scripts/alongkit/webdev/browser.py`:
  - Update `connect_playwright` `ImportError` message so it gives actionable installation/diagnostics guidance instead of a circular "Run via 'along webdev'" hint.
- `scripts/alongkit/webdev/runner.py`:
  - Fix `handle_shot_cli`: set `defaults.origins` from `session.get_origin(args.url)`, pass explicit `"path": os.path.abspath(args.out)` on the `screenshot` step, and pass a valid directory to `keep_evidence_dir` only when needed.
  - Fix `run_scenario`: recognize both `"screenshot" in step_obj` and `step_obj.get("action") == "screenshot"` when collecting evidence; only attach `setup_origin_guard` when `origins` is non-empty (or allow navigated origins).

### 2. Fix `session start/step/save` validation and browser error handling (`REQ-3`)
- `scripts/alongkit/webdev/steps.py`:
  - Define `KNOWN_STEP_ACTIONS` and `validate_step(step)` so unknown or malformed step dicts are rejected with `ValueError`.
  - Replace silent `return {"action": action or "unknown", "ok": True}` in `execute_step` with `raise ValueError(...)`.
  - Implement `wait_for` (`timeout_ms`, `selector`, `url`) and `viewport` / `set_viewport` step execution.
- `scripts/alongkit/webdev/daemon.py`:
  - In `_worker_target`: record `self.startup_error` when `create_browser_session` fails (non-hermetic), expose it in `/status`, and fail `session_start` with a clear error instead of leaving a broken daemon with `self.page = None`.
  - In `execute_step`: validate step payload via `steps.validate_step(step_obj)` before execution; if `not is_hermetic and self.page is None`, return `{"ok": False, "error": ...}` without appending to `self.transcript`. Never append invalid or failed steps to `self.transcript`.
  - In `normalize_step_payload`: reject YAML/string payloads that produce dicts with unknown action keys (such as `goto:http://...` -> `{"goto:http://...": None}` or `screenshot:test.png` -> `{"screenshot:test.png": None}`) with a clear `ValueError`.
  - In `save_transcript`: resolve `defaults.origins` from `.along/webdev.yaml` and navigated URLs in the transcript instead of hardcoding `5173`/`8000`.

### 3. Fix `checklist compile` runnable steps and project origins (`REQ-4`)
- `scripts/alongkit/webdev/checklist.py`:
  - Load `.along/webdev.yaml` via `config.load_config(repo_root)` to populate `defaults.origins`, `services`, `viewport`, and `theme` (deriving origins from service `probe.url` or `static_port` if `cfg.origins` is empty).
  - Compile actionable checklist items using `NLScenarioCompiler` (template backend) with the resolved `base_url` / `allowed_origins`, so items containing routes, actions, layout checks, or screenshot directives produce runnable `steps`. Keep `steps: []` only for purely descriptive prose items (preserving `NOT RUN: not-compiled`).

### 4. Fix `nl --dry-run` viewport, layout check, and screenshot parsing (`REQ-5`)
- `scripts/alongkit/webdev/compiler.py`:
  - Extract viewport directives (`at 375x812`, `on 375x812`, `mobile-375x812`, etc.) into `checks[0]["matrix"]["viewport"]` and strip them before matching navigation/action phrases.
  - Extend segment splitting to split on `,` and ` and ` / ` и ` before all supported action verbs (`check`, `verify`, `assert`, `screenshot`, `take screenshot`, `open`, `visit`, `click`, `fill`, `type`, `wait`, Russian equivalents).
  - Compile layout checks (`check layout`, `verify layout`, `проверь верстку`) into a real horizontal-overflow `eval` assertion (`document.documentElement.scrollWidth <= window.innerWidth`).
  - Ensure bare `screenshot` compiles cleanly to `{"action": "screenshot", "path": "screenshot.png"}`.

### 5. Eliminate `webdev` orphan blackboard warning in `along doctor` (`REQ-6`)
- `scripts/alongkit/session.py`:
  - Add `WEBDEV_DIRNAME: str = "webdev"` to `RESERVED_SESSION_DIRS`.

### 6. Dashboard browser test example and `testing/` folder (`REQ-7`)
- `.gitignore`: add `testing/`.
- `.along/webdev.yaml`: define the `dashboard` service (`python scripts/along_dash.py --web --no-browser --port 8765`, HTTP probe `http://127.0.0.1:8765/`) and origin `http://127.0.0.1:8765`.
- `examples/webdev-dashboard-test.yaml`: simple declarative browser test scenario for the Along dashboard (opens `http://127.0.0.1:8765/`, checks layout / no horizontal overflow, verifies dashboard content, captures screenshots).
- `examples/run_dashboard_browser_test.py` (or direct `along webdev run` usage documented in the scenario): runs the dashboard browser test via `along webdev` and stores screenshots per session under `testing/<session-id>/` (e.g. `testing/20261204-HHMMSS/`).
- Run the dashboard browser test end-to-end on Windows to verify live CfT + Playwright auto-bootstrap and inspect the resulting screenshots in `testing/<session-id>/`.

## Verification Plan

1. Add/update hermetic unit tests in:
   - `tests/test_webdev_bootstrap.py` (runtime bootstrap gating, `shot` origins and output path)
   - `tests/test_webdev_interactive.py` (malformed step rejection, failed browser startup, canonical `session save`, `checklist compile` with `.along/webdev.yaml` origins and actionable items)
   - `tests/test_webdev_local_llm.py` (`nl --dry-run` with `"Open /inbox at 375x812, check layout and screenshot"`)
   - `tests/test_webdev_engine.py` (`validate_step`, `wait_for`, unknown step rejection, `RESERVED_SESSION_DIRS` containing `"webdev"`)
2. Run full test suite via `python .along/scripts/test.py`.
3. Run live verification on Windows:
   - `along webdev nl --url http://localhost:35173 --dry-run "Open /inbox at 375x812, check layout and screenshot"`
   - `along webdev shot` and `along webdev session start/step/save/stop`
   - Run the dashboard browser test example and verify screenshots are created in `testing/<session-id>/` and ignored by `git status`.
   - Run `along doctor` to confirm no `webdev` orphan blackboard warning.
