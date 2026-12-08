---
protocol: along
protocol_version: "4.9.1"
slug: pipeline-harness-default-model
type: bug
status: done
completed: 2026-12-08
priority: medium
created: 2026-12-08
updated: 2026-12-08
agent: antigravity
tags: [orchestrator, opencode, runner, config]
blocked_by: []
related: []
plan_status: approved
---

# Use harness config default model when pipeline model is unset

## Problem

All CLI runtime adapters (`ClaudeCodeRunner`, `CodexRunner`, `OpenCodeRunner`, `DeepSeekHarnessRunner`, `PiRunner`) omit `--model` / `-m` when `model` is unset so the underlying harness uses the default model from its own config (`~/.claude`, `~/.codex/config.toml`, `~/.config/opencode`, `~/.pi/agent`, DSH config).

However, two pipeline definitions (`tests/webdev/dashboard-visual-smoke/pipeline.yaml` and `tests/pipelines/opencode-two-stage/pipeline.yaml`) hardcode `model: "${env:ALONG_OPENCODE_MODEL:-DeepSeek-A}"`, and `.env.example` leaves `ALONG_OPENCODE_MODEL=DeepSeek-A` uncommented. When `ALONG_OPENCODE_MODEL` is unset in `.env`, the fallback resolves to bare `"DeepSeek-A"` (a provider name without `/<model>`), forcing `OpenCodeRunner` to emit `-m DeepSeek-A` and causing `opencode` to fail with `Invalid model reference: DeepSeek-A` instead of using its configured default model. Additionally, resolving `${env:VAR}` without a fallback yields `""`, which `orchestration_profiles.py` and `BaseRunner` should normalize to `None` rather than keeping empty strings in stage metadata and event payloads.

## Requirements

- REQ-1: `tests/webdev/dashboard-visual-smoke/pipeline.yaml` and `tests/pipelines/opencode-two-stage/pipeline.yaml` MUST resolve `defaults.model` from `"${env:ALONG_OPENCODE_MODEL}"` without a `:-DeepSeek-A` fallback, and `.env.example` MUST keep `ALONG_OPENCODE_MODEL` commented out (documenting `provider/model` format if overridden).
- REQ-2: `alongkit.orchestration_profiles` and `alongkit.runner.base.BaseRunner` MUST normalize empty or whitespace-only `model` and `effort` values to `None` so unset `${env:VAR}` expressions omit model flags uniformly across all runtime adapters and emit `model=None` in dry-run and event records.
- REQ-3: Automated tests in `tests/test_pipeline_orchestrator.py` and `tests/test_webdev_scenarios.py` MUST verify that unset `ALONG_OPENCODE_MODEL` resolves `model` to `None`, omits `-m`/`--model` across all CLI runtime adapters, and preserves explicit `.env` / `--model` overrides.

## Acceptance Criteria

- [x] `tests/webdev/dashboard-visual-smoke/pipeline.yaml` and `tests/pipelines/opencode-two-stage/pipeline.yaml` leave `model` unset (`None`) when `ALONG_OPENCODE_MODEL` is not configured.
- [x] All runtime adapters (`claude`, `codex`, `opencode`, `deepseek`, `pi`) omit model CLI flags when `model` is `None` or empty string, letting each harness use its own config default.
- [x] `along webdev` pipeline dry-run (`compile.ps1 -DryRun`) and targeted + full test suites pass cleanly.
