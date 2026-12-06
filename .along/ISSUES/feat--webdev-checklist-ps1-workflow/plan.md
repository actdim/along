# Execution Plan: Encapsulate MD checklist, orchestrated YAML compilation, and PowerShell WebDev workflow

Execution Mode: Role-Based

## Goal

Deliver a complete, two-loop WebDev scenario workflow:
1. **Build Loop (`MD -> Orchestrator -> YAML`)**: `checklist.md` + `orchestrator.yaml` + `compile.ps1` -> `along orchestrate webdev` builds a deterministic skeleton (`checklist compile`), invokes the configured external CLI harness (`claude-code`, `codex`, `opencode`, `dsh`, or `generic`) with `/along-webdev` DSL rules, merges and validates `steps` against `webdev.schema` and `KNOWN_STEP_ACTIONS` (with bounded retries), and writes `scenario.yaml`.
2. **Execution Loop (`YAML -> Browser`)**: `scenario.yaml` + `run.ps1` -> `along webdev run` executes deterministically with zero LLM calls and automatically tears down services that the run itself started.

## Architectural Decisions & Edge-Case Mitigations

1. **Deterministic Skeleton + Controlled LLM Steps Merge**:
   - `checklist.compile_checklist()` generates the authoritative `meta`, `services`, `defaults`, and `checks[*]` (`id`, `title`, `ac`, `matrix`).
   - The LLM runtime is prompted to return YAML `checks` (fenced `yaml` block or raw YAML on stdout, avoiding child `PreToolUse` write-gate denials when no `.along/ISSUES/` issue is active).
   - The orchestrator merges compiled `steps` (and optional `not_run`) by check `id` onto the deterministic skeleton so metadata, origins, services, and viewport/theme matrices cannot be corrupted or hallucinated.
   - Every check without `not_run` must contain at least one step, and every step must pass `steps.resolve_step_action(step)` and `locators.validate_coordinates_allowed(step)`. Validation errors are fed back into bounded retry prompts (`max_retries`, default `2`).
2. **Standalone Ad-Hoc Runner Support (`BaseRunner.allow_adhoc`)**:
   - `BaseRunner` currently raises `RuntimeError` in `resolve_active_issue()` when no issue is `in-progress`, and `handoff.create_run_record()` would create `.along/.session/adhoc/` (which `closeout_status` flags as an orphan blackboard).
   - Adding `allow_adhoc: bool = False` to `BaseRunner.__init__` allows standalone `along orchestrate webdev` runs to resolve `slug = self.issue_slug or "adhoc"` without raising and keeps run records in-memory when no `.along/.session/<slug>` exists on disk.
3. **Self-Contained Service Teardown in `webdev/runner.py`**:
   - Before `services.serve_up()`, `run_scenario()` records which requested services are already `running` (with live PID) or `attached`.
   - In `finally:`, `run_scenario()` calls `services.serve_down()` strictly for services newly started by this run (`started_by_along == True` and not previously active).

## Steps

### Step 1: Self-Contained `webdev/runner.py` Service Teardown & `checklist.py` Header Guidance (`REQ-1`, `REQ-2`)
1. `scripts/alongkit/webdev/runner.py`:
   - Snapshot pre-existing active/attached services before `services.serve_up()`.
   - Wrap check execution and reporting in `try ... finally` and call `services.serve_down(repo_root, service_names=started_by_this_run)` in `finally`.
2. `scripts/alongkit/webdev/checklist.py`:
   - Emit concise YAML header comments when writing `output_path` (`# Source checklist: ...`, `# Compile via orchestrator: along orchestrate webdev ...`, `# Run directly: along webdev run ...`).
3. Add unit tests in `tests/test_webdev_scenarios.py` and `tests/test_webdev_interactive.py` verifying selective service teardown and header comments.

### Step 2: Orchestrator WebDev Compiler (`orchestration_profiles.py`, `runner/base.py`, `orchestrator.py`, `commands/orchestrator.py`) (`REQ-3`, `REQ-4`, `REQ-5`)
1. `scripts/alongkit/orchestration_profiles.py`:
   - Support optional `webdev` block (`runtime`, `model`, `timeout`, `max_retries`, `args`, `context_files`) in `validate_profile_dict()`, `load_profile_from_file()`, and `resolve_orchestration_profile()`.
   - Make the 4 code `roles` optional when `webdev` is present in a profile/config file; add helper `resolve_webdev_orchestration_config(repo_root, config_path=..., profile=..., overrides=...)`.
2. `scripts/alongkit/runner/base.py`:
   - Add `allow_adhoc: bool = False` to `BaseRunner.__init__`; when `allow_adhoc=True` and no matching active issue/session exists on disk, return `self.issue_slug or "adhoc"` in `resolve_active_issue()` and skip writing `.along/.session/<slug>/runs/` files.
3. `scripts/alongkit/orchestrator.py`:
   - Implement `build_webdev_compile_brief(...)`, `extract_and_merge_webdev_yaml(raw_output, skeleton)`, `validate_compiled_webdev_scenario(scenario_dict)`, and `compile_webdev_scenario(...)` (supporting `dry_run`, `runner_factory` injection for hermetic tests, bounded retries on invalid YAML / unknown step actions, atomic `scenario.yaml` write with header comments, and optional `run_after=True` delegation to `webdev.runner.run_scenario`).
4. `scripts/alongkit/commands/orchestrator.py`:
   - Route `along orchestrate webdev <checklist> --out <scenario.yaml> [--config <orchestrator.yaml>] [--profile <name>] [--runtime <rt>] [--model <m>] [--timeout <sec>] [--max-retries <n>] [--context <file>...] [--run] [--headed] [--keep-evidence <dir>] [--dry-run] [--json]`.
5. Add hermetic unit tests in `tests/test_webdev_orchestrator.py` testing config validation, `--dry-run`, YAML extraction + skeleton merge, retry on hallucinated step verbs, standalone execution without `.along/.session/` pollution, and `--run` chaining.

### Step 3: Turnkey Demo Folders (`visual-smoke` & `interactive-hud`), PowerShell Scripts, Skill & Docs (`REQ-6`, `REQ-7`)
1. Remove obsolete root fixture wrappers/duplicates (`tests/fixtures/webdev/run_dashboard_browser_test.py`, `tests/fixtures/webdev/demo_dashboard_interactive.py`, `tests/fixtures/webdev/dashboard-checklist.md`, `tests/fixtures/webdev/webdev-dashboard-test.yaml`).
2. Create `tests/fixtures/webdev/demos/visual-smoke/`:
   - `checklist.md`: natural-language Dashboard visual verification checklist (`C1` desktop 1440x900, `C2` mobile 375x812) plus route/selector notes for deterministic compilation.
   - `orchestrator.yaml`: declarative compiler config (`runtime: claude-code`, `timeout: 300`, `max_retries: 2`, `context_files: [.along/webdev.yaml]`, with comments showing `codex`, `opencode`, `dsh`).
   - `compile.ps1`: runs `along orchestrate webdev checklist.md --out scenario.yaml --config orchestrator.yaml` (supports `-Runtime`, `-Model`, `-DryRun`, `-Run`, `-Headed`; includes header comment with direct CLI command).
   - `scenario.yaml`: ready deterministic YAML scenario with header CLI comment.
   - `run.ps1`: runs `along webdev run scenario.yaml` (supports `-Headed`, `-Check`, `-KeepEvidence`; includes header comment with direct CLI command).
3. Create `tests/fixtures/webdev/demos/interactive-hud/`:
   - `checklist.md`: natural-language interactive human-in-the-loop HUD scenario (`DEMO-LIVE` and `DEMO-SIMULATED`).
   - `orchestrator.yaml`: declarative compiler config (`runtime: claude-code`, overrides documented).
   - `compile.ps1`: runs `along orchestrate webdev` for `interactive-hud`.
   - `scenario.yaml`: static YAML on disk with `DEMO-LIVE` (`wait_for_user` HUD) and `DEMO-SIMULATED` (`wait_for_user` with `simulate_js`).
   - `run.ps1`: runs `scenario.yaml` (`--check DEMO-LIVE --headed` by default; `-Simulate` switches to `--check DEMO-SIMULATED`, optional `-Headless`).
4. Update `skills/along-webdev/SKILL.md` and `docs/topic--webdev-verification.md` to document both the interactive in-harness workflow and the `along orchestrate webdev` folder workflow (`checklist.md` + `orchestrator.yaml` + `compile.ps1` + `scenario.yaml` + `run.ps1`).
5. Add tests in `tests/test_webdev_scenarios.py` validating both demo folders (`orchestrator.yaml` schema, `scenario.yaml` schema + hermetic `run_scenario`, and `compile.ps1 -DryRun`).

## Verification Plan
- Targeted suite: `python .along/scripts/test.py tests/test_webdev_orchestrator.py tests/test_webdev_scenarios.py tests/test_webdev_interactive.py tests/test_webdev_engine.py tests/test_webdev_services.py tests/test_orchestrator.py tests/test_orchestration_profiles.py -q`
- PowerShell launcher verification:
  - `powershell -NoProfile -ExecutionPolicy Bypass -File tests/fixtures/webdev/demos/visual-smoke/compile.ps1 -DryRun`
  - `powershell -NoProfile -ExecutionPolicy Bypass -File tests/fixtures/webdev/demos/interactive-hud/compile.ps1 -DryRun`
  - `powershell -NoProfile -ExecutionPolicy Bypass -File tests/fixtures/webdev/demos/interactive-hud/run.ps1 -Simulate -Headless`
- Typography & KB gates: `python scripts/sanitize_typography.py . --check -q` and `python scripts/along_kb_sync.py`
- Full parallel suite: `python .along/scripts/test.py -q`
