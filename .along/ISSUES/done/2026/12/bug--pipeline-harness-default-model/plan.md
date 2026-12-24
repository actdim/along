# Execution Plan: Use Harness Config Default Model When Pipeline Model Is Unset

Execution Mode: Direct

## Goal

Remove the invalid `:-DeepSeek-A` default model fallback from pipeline YAML fixtures and `.env.example`, and normalize blank `${env:...}` `model`/`effort` values to `None` in `orchestration_profiles.py` and `BaseRunner` so all agent runtimes honor their own harness config defaults unless explicitly overridden.

## Steps

### Step 1: Remove Hardcoded `:-DeepSeek-A` Fallbacks and Normalize Blank `model`/`effort` (`REQ-1`, `REQ-2`)
1. Update `tests/webdev/dashboard-visual-smoke/pipeline.yaml` and `tests/pipelines/opencode-two-stage/pipeline.yaml` to set `model: "${env:ALONG_OPENCODE_MODEL}"` (no `:-DeepSeek-A` fallback). Update the usage comment in `tests/webdev/dashboard-visual-smoke/compile.ps1` and comment out `# ALONG_OPENCODE_MODEL=provider/model` in `.env.example` with a note that leaving it unset uses the OpenCode config default.
2. Update `scripts/alongkit/orchestration_profiles.py` (`_normalize_stage_dict`, `resolve_pipeline_config`, `resolve_orchestration_profile`) to normalize blank/whitespace-only `model` and `effort` values to `None`, and update `scripts/alongkit/runner/base.py` (`BaseRunner.__init__` and `execute_run()`) to normalize blank/whitespace `model`/`effort` to `None`.

### Step 2: Add Regression Tests and Verify (`REQ-3`)
1. Add assertions in `tests/test_pipeline_orchestrator.py` and `tests/test_webdev_scenarios.py` verifying:
   - Loading `tests/webdev/dashboard-visual-smoke/pipeline.yaml` and `tests/pipelines/opencode-two-stage/pipeline.yaml` with `ALONG_OPENCODE_MODEL` unset yields `model: None` and `OpenCodeRunner` omits `-m`.
   - Setting `ALONG_OPENCODE_MODEL` in `.env` or passing `--model` still overrides cleanly.
   - All 5 CLI runtime adapters (`ClaudeCodeRunner`, `CodexRunner`, `OpenCodeRunner`, `DeepSeekHarnessRunner`, `PiRunner`) omit `--model`/`-m` when `model` is `None` or `""`.
2. Run verification commands:
   - `python .along/scripts/test.py tests/test_pipeline_orchestrator.py tests/test_webdev_scenarios.py tests/test_orchestration_profiles.py tests/test_runtime_adapters.py -q`
   - `powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/compile.ps1 -DryRun`
   - `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
   - `python .along/scripts/test.py -q`
