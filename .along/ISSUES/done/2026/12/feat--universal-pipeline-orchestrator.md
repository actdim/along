---
protocol: along
protocol_version: "4.9.1"
slug: universal-pipeline-orchestrator
type: feat
status: done
completed: 2026-12-07
priority: high
created: 2026-12-06
updated: 2026-12-07
agent: antigravity
tags: [orchestrator, pipeline, opencode, env, runner, integration]
blocked_by: []
related: [feat--webdev-checklist-ps1-workflow, feat--orchestrator-webdev-pipeline, feat--pi-harness-support]
plan_status: approved
---

# Universal pipeline orchestrator, global .env interpolation, and OpenCode integration test

## Problem

Currently, Along's external CLI orchestration (`along orchestrate`) and YAML configuration stack suffer from three structural limitations:
1. **No universal stage pipeline**: `alongkit.orchestration_profiles` and `alongkit.orchestrator` hardcode four software-engineering roles (`scout`, `architect`, `implementer`, `reviewer`) tied exclusively to `.along/ISSUES/<slug>/`, and force artificial `mode` buckets (`direct`, `team-native`, `cross-runtime`) even though every CLI orchestrator run dispatches subprocess stages. Arbitrary multi-stage workflows (NL-to-YAML compilation, multi-model verify/rework loops, prompt+skill chains) cannot be expressed declaratively as `stages:` without bespoke Python code.
2. **Runner friction for standalone & OpenCode execution**: `BaseRunner.resolve_active_issue()` raises when invoked outside an active issue, `handoff.create_run_record()` pollutes `.along/.session/`, `RunResult` omits normalized parsed `text`, `effort` is not wired from `BaseRunner`/profiles into native adapters (`claude --effort`, `opencode model#effort`), and `OpenCodeRunner` lacks Windows multiline prompt safety (`--file` fallback on Windows `.cmd` wrappers).
3. **Fragmented `.env` handling across YAML configs**: Only `services.*.env` inside `.along/webdev.yaml` reads `.env` values. Orchestration pipeline YAMLs, `webdev.yaml` URLs/options, and `webdev` scenario YAMLs cannot resolve `${env:VAR}` / `${env:VAR:-default}` from gitignored `.env` files, making local model IDs (such as `DeepSeek-A` for `opencode`) hard to configure without hardcoding machine-specific values.

## Requirements

- REQ-1: `alongkit.envcfg` MUST provide canonical `.env` loading (`os.environ` > local dir `.env` > `.along/.env` > repo root `.env`) and recursive `${env:VAR}` / `${env:VAR:-default}` string interpolation, and MUST be wired uniformly into orchestration profiles/pipeline YAMLs (`orchestration_profiles.py`), `.along/webdev.yaml` (`webdev/config.py`, keeping `services.*.env` masked until `serve_up`), and `webdev` scenario YAMLs (`webdev/schema.py`).
- REQ-2: Root `.gitignore` MUST keep `.env` and `*.env` untracked, and repository MUST provide a tracked `.env.example` template documenting optional variables (including `ALONG_OPENCODE_MODEL=DeepSeek-A`) without secrets.
- REQ-3: `alongkit.runner.base.BaseRunner`, `claude.py`, `codex.py`, `opencode.py`, `deepseek.py`, and `alongkit.commands.ops` MUST expose `RunResult.text`, support `allow_adhoc: bool = False` (avoiding `.along/.session/` pollution outside issues), support `effort` mapping (`claude --effort`, `opencode provider/model#effort` when no `#` is present, explicit warning + `args` escape hatch where CLI lacks an effort flag), and handle Windows multiline prompts in `OpenCodeRunner` safely via `--file` temp attachment.
- REQ-4: `alongkit.orchestration_profiles`, `alongkit.orchestrator`, and `alongkit.commands.orchestrator` MUST support unified `stages:` YAML pipelines (`defaults:` + ordered `stages:` of deterministic `run:` commands and universal `agent:` stages with `runtime`, `model`, `effort`, `args`, `env_passthrough`, `skills`, `context_files`, `prompt`/`prompt_file`, `output_file`/`extract`, `validate`, `expect_verdict`, `on_fail`, `max_retries`) without requiring any `mode:` field or 4 hardcoded roles, executable via `along orchestrate pipeline <config_or_template.yaml> [--runtime ...] [--model ...] [--effort ...] [--set KEY=VAL] [--events-file <path>] [--dry-run] [--json]`, while preserving existing `along orchestrate <slug>` compatibility.
- REQ-5: Repository MUST include an isolated non-WebDev multi-stage OpenCode integration pipeline (`tests/pipelines/opencode-two-stage/pipeline.yaml` resolving model `${env:ALONG_OPENCODE_MODEL:-DeepSeek-A}` from `.env` and chaining Stage 1 output via `context_files` into Stage 2 output) and comprehensive tests in `tests/test_pipeline_orchestrator.py` (hermetic CI tests for `.env`, `stages:`, `effort`, `on_fail` loops, `allow_adhoc`, structured JSONL progress events, worker-thread signal safety, and simulated two-stage OpenCode execution, plus opt-in `ALONG_LIVE_LLM_TESTS=1` real `opencode` verification registered in `tests/_integration.py`).
- REQ-6: `PipelineOrchestrator` MUST emit structured lifecycle progress events (`run_started`, `stage_started`, `stage_retry`, `stage_finished`, `needs_input`, `run_finished`) via an optional `on_event` callback and append-only JSONL output when `--events-file` (or an active issue run dir) is configured (keeping `allow_adhoc` runs without `--events-file` free of `.along/.session/` disk writes), and `orchestrator.py` MUST guard `signal.signal()` registration with `threading.current_thread() is threading.main_thread()` so execution inside worker threads never raises `ValueError`.

## Acceptance Criteria

- [x] `alongkit.envcfg` resolves `.env` (`${env:VAR}` and `${env:VAR:-default}`) consistently across orchestration YAML configs, `.along/webdev.yaml`, and `webdev` scenario YAMLs while preserving service secret masking and ignoring JS `${...}` template literals.
- [x] `along orchestrate pipeline <config.yaml>` executes unified `stages:` pipelines (supporting `run:`, `agent:` with `skills`, `context_files`, `output_file`/`extract`, `validate`, `expect_verdict`, and bounded `on_fail` loops) without requiring `mode:` or an active `.along/ISSUES/` session.
- [x] `BaseRunner` supports `allow_adhoc`, `effort` translation, and `RunResult.text`; `OpenCodeRunner` passes multiline Windows prompts safely via `--file`.
- [x] `PipelineOrchestrator` emits structured stage progress events (`on_event` + `--events-file` JSONL) and `orchestrator.py` handles `signal.signal()` safely outside the main thread.
- [x] Non-WebDev two-stage OpenCode pipeline fixture (`tests/pipelines/opencode-two-stage/pipeline.yaml`) reads `ALONG_OPENCODE_MODEL` from `.env`, passes Stage 1 output into Stage 2, and is covered by hermetic unit tests plus an opt-in live `ALONG_LIVE_LLM_TESTS=1` test in `tests/test_pipeline_orchestrator.py`.
- [x] Automated tests (`test_pipeline_orchestrator.py`, `test_orchestrator.py`, `test_orchestration_profiles.py`, `test_webdev_services.py`, full suite) pass cleanly.
