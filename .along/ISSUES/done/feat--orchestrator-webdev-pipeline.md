---
protocol: along
protocol_version: "4.9.1"
slug: orchestrator-webdev-pipeline
type: feat
status: done
completed: 2026-12-08
priority: medium
created: 2026-12-06
updated: 2026-12-08
agent: antigravity
tags: [orchestrator, webdev, pipelines, runtimes, live-mode]
blocked_by: [feat--universal-pipeline-orchestrator, feat--webdev-checklist-ps1-workflow]
related: [feat--pi-harness-support]
plan_status: approved
---

# Pipeline templates, live interactive handoffs, and autonomous WebDev verification loops

## Problem

Once the universal `stages:` pipeline engine (`feat--universal-pipeline-orchestrator`) and dual-mode WebDev scenario folders (`feat--webdev-checklist-ps1-workflow`) are in place, two operational capabilities remain:
1. **Reusable pipeline templates (`webdev-compile-and-verify`, `team-loop`)**: Operators currently copy boilerplate `pipeline.yaml` stage definitions per folder instead of referencing named built-in/repo templates (`along orchestrate pipeline webdev-compile-and-verify --set input=checklist.md --set out=scenario.yaml`).
2. **Interactive live-session coordination inside headless/autonomous pipelines**: When an orchestrated pipeline runs `along webdev run` (or `session`) against a scenario with `wait_for_user` without `simulate_js`, there is no structured status/exit contract translating interactive UI waits into orchestrator `status: needs-input` pauses vs fail-fast behavior in unattended autonomous profiles.

## Requirements

- REQ-1: `alongkit.orchestration_profiles` and `alongkit.orchestrator` MUST support shipped named pipeline templates (`webdev-verify` with alias `webdev-compile-and-verify`, and `team-loop`) parametrized via `--set KEY=VAL` so common workflows execute without duplicating YAML files.
- REQ-2: `alongkit.webdev.runner` and `alongkit.orchestrator` MUST coordinate live interactive `wait_for_user` / `session` states: structured exit code `3` (`EXIT_NEEDS_INPUT`) and JSON handoff pausing pipeline execution with `status: needs-input` + resumable stage checkpoint when `interactive: true` (alias `allow_needs_input: true`) is configured, and failing fast in unattended autonomous runs.
- REQ-3: `docs/topic--multi-runtime-orchestration.md`, `docs/topic--webdev-verification.md`, and hermetic tests in `tests/test_webdev_orchestrator_e2e.py` MUST verify template resolution, cross-stage failure rework loops with `on_fail`, and `needs-input` pause/resume transitions.

## Acceptance Criteria

- [x] Named pipeline templates resolve cleanly from built-in/repo `.along/orchestration/` catalog with `--set` parameter substitution.
- [x] Pipeline stages coordinate `wait_for_user` interactive pauses (`needs-input`) vs fail-fast autonomous mode.
- [x] Hermetic tests and documentation pass cleanly.
