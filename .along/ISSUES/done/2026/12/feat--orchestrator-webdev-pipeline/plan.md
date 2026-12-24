# Execution Plan: Pipeline Templates & Live Interactive Orchestrator Handoffs

Execution Mode: Role-Based

Order in Roadmap: #3 (Depends on `#1: feat--universal-pipeline-orchestrator` and `#2: feat--webdev-checklist-ps1-workflow`; prerequisite for `#6: feat--unified-daemon-dashboard-service`)

## Goal

Provide shipped, parameterized `stages:` pipeline templates (`webdev-verify` / `webdev-compile-and-verify`, `team-loop`) and a deterministic `needs-input` pause/checkpoint/resume contract between `alongkit.webdev` and `alongkit.orchestrator`.

## Architecture & Invariants (Critical Guardrails)

1. **Shipped Named Pipeline Templates (`scripts/alongkit/orchestration_profiles.py`)**:
   - Register `BUILTIN_PIPELINES` (resolved by `along orchestrate pipeline <name>` when `<name>` is not an existing filesystem path, with `.along/orchestration/<name>.yaml` taking precedence over built-ins):
     - `webdev-verify` (with alias `webdev-compile-and-verify` so both names in ticket/CLI work identically):
       - Default variables (overridable via `--set KEY=VAL` and `${env:...}`): `input=checklist.md`, `out=scenario.yaml`, `issue=unbound`, `headless_flags=` (optional `--headed` / `--simulate`).
       - Stages:
         1. `scaffold` (`run:`): `along webdev checklist compile "{input}" --issue "{issue}" --out "{out}.skeleton.yaml"`
         2. `compile_scenario` (`agent:`): `skills: ["along-webdev"]`, `context_files: ["{input}", "{out}.skeleton.yaml"]`, `output_file: "{out}"`, `extract: "yaml"`, `validate: "along webdev validate \"{out}\" --strict"`, `on_fail: "compile_scenario"`, `max_retries: 2`
         3. `verify_browser` (`run:`): `along webdev run "{out}" --json`, `on_fail: "compile_scenario"`, `max_retries: 2`, `interactive: true` (honors `needs-input` pause when `--headed` / interactive wait is triggered, while reworking YAML on normal `FAIL` exit code `1`).
     - `team-loop`:
       - Default variables: `task`, `test_cmd=along test`, `review_out={out_dir}/review.md`.
       - Stages: `implement` (`agent:`) -> `test` (`run: "{test_cmd}"`, `on_fail: "implement"`) -> `review` (`agent:`, `expect_verdict: true`, `on_fail: "implement"`).
   - Expose `list_pipeline_names(repo_root)` alongside `list_profile_names(repo_root)`.

2. **Deterministic `needs-input` Exit & Pause/Resume Contract (`webdev/steps.py`, `webdev/runner.py`, `along_webdev.py`, `orchestrator.py`)**:
   - Define `EXIT_NEEDS_INPUT = 3` (distinct from `0` = PASS, `1` = FAIL, `2` = usage/schema error) and `WebdevNeedsInputError(RuntimeError)` carrying `{check_id, step_index, message}`.
   - In `scripts/alongkit/webdev/steps.py` (`_execute_wait_for_user`):
     - When `not headed and not simulate_js and mode != "stdin"`:
       - If autonomous mode is active (`profiles.autonomous_from_env()`) or interactive pause is not requested, raise `WebdevNeedsInputError` so `runner.run_scenario()` records check status `"NEEDS_INPUT"`, outputs `{"status": "needs-input", "reason": "wait_for_user", "check_id": cid, "message": message, ...}` in `along webdev run --json`, and returns exit code `EXIT_NEEDS_INPUT` (`3`).
   - Unified stage configuration field in `PipelineOrchestrator`:
     - Canonical stage boolean: `interactive: bool = False` (accept `allow_needs_input: bool` as a backward-compatible alias in `validate_pipeline_dict()`).
     - Behavior when a `run:` stage exits with code `3` (or emits JSON `{"status": "needs-input"}`) OR an `agent:` stage returns `outcome == "needs-input"`:
       - If `profiles.autonomous_from_env()` is `True` OR stage `interactive` is `False`: fail fast immediately with `status: "failed"` (`reason: "Stage '<id>' requires interactive operator input in unattended run"`), bypassing `on_fail` retry loops.
       - If stage `interactive` is `True` and not autonomous: DO NOT trigger `on_fail` retries; emit `needs_input` event to `on_event` / `--events-file`, write a resumable checkpoint JSON (`--checkpoint-file <path>`, or `.along/.session/<slug>/runs/<run_id>.checkpoint.json` when bound to an issue), and return `{"status": "needs-input", "run_id": ..., "paused_stage": stage_id, "paused_stage_index": idx, "reason": ...}` (CLI exits `3`).
   - Stage Resume Primitive (consumed directly by `#6` REQ-8):
     - Support `--from-stage <stage_id>` and `--checkpoint-file <path>` (`--resume`) on `PipelineOrchestrator` and `along orchestrate pipeline`, skipping already-completed stages recorded before `paused_stage` and resuming cleanly from `paused_stage` with preserved `vars_map` and `run_id`.

## Steps

### Step 1: Shipped Named Pipeline Templates & Alias Resolution (`REQ-1`)
1. Add `BUILTIN_PIPELINES` (`webdev-verify`, alias `webdev-compile-and-verify`, and `team-loop`) and `resolve_pipeline_config()` template lookup in `scripts/alongkit/orchestration_profiles.py`.
2. Ensure `${env:VAR:-default}`, `--set KEY=VAL`, and CLI `--runtime` / `--model` / `--effort` overrides apply uniformly across built-in templates and `.along/orchestration/*.yaml` files.

### Step 2: Structured `EXIT_NEEDS_INPUT` (Exit Code 3), Stage `interactive: true` & Checkpoint Resume (`REQ-2`)
1. Add `EXIT_NEEDS_INPUT = 3` and `WebdevNeedsInputError` in `scripts/alongkit/webdev/steps.py`, `runner.py`, and `scripts/along_webdev.py` (`--json` structured `"status": "needs-input"` output).
2. Update `PipelineOrchestrator` (`scripts/alongkit/orchestrator.py`) and `scripts/alongkit/commands/orchestrator.py` to support `interactive: true` (alias `allow_needs_input: true`), pause vs fail-fast autonomous enforcement, checkpoint persistence (`--checkpoint-file`), and stage resume (`--from-stage <stage_id>` / `--resume`).

### Step 3: E2E Hermetic Tests & Documentation (`REQ-3`)
1. Create `tests/test_webdev_orchestrator_e2e.py` verifying:
   - `webdev-verify` (and `webdev-compile-and-verify` alias) + `team-loop` resolution and `--dry-run` / mocked execution.
   - Cross-stage `on_fail` rework loop where `verify_browser` fails with exit `1` on attempt 1, feeds failure output back into `compile_scenario`, and passes on attempt 2.
   - `wait_for_user` without `simulate_js` returning exit `3` (`needs-input`), pausing `PipelineOrchestrator` with `status: "needs-input"` + checkpoint file when `interactive: true`, resuming from `paused_stage` via `--checkpoint-file` / `--from-stage`, and failing fast without retry when `ALONG_PROFILE=autonomous` or `interactive: false`.
2. Update `docs/topic--multi-runtime-orchestration.md` and `docs/topic--webdev-verification.md`, then run `python scripts/along_kb_sync.py`.

## Verification Plan
- `python .along/scripts/test.py tests/test_webdev_orchestrator_e2e.py tests/test_pipeline_orchestrator.py tests/test_orchestration_profiles.py tests/test_webdev_interactive.py -q`
- `python scripts/along_exec.py orchestrate pipeline webdev-verify --set input=tests/webdev/dashboard-visual-smoke/checklist.md --set out=testing/smoke.yaml --dry-run`
- `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q`
