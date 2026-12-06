---
protocol: along
protocol_version: "4.9.1"
slug: orchestrator-webdev-pipeline
type: feat
status: open
priority: medium
created: 2026-12-06
updated: 2026-12-06
agent: antigravity
tags: [orchestrator, webdev, pipelines, runtimes, live-mode]
blocked_by: []
related: [feat--webdev-dashboard-visual-testing, feat--pi-harness-support]
---

# Cross-runtime orchestrator integration for WebDev pipelines and live mode

## Problem

Currently `alongkit.orchestration_profiles` and `alongkit.orchestrator` (`along orchestrate`) support only the fixed 4-role code implementation loop (`scout`, `architect`, `implementer`, `reviewer`). Meanwhile, the primary `along-webdev` workflow assumes an operator or agent enters from inside an interactive agent harness and invokes the `/along-webdev` skill directly.

Along needs an external CLI-driven orchestration path where `along orchestrate` can run a declarative multi-step WebDev verification pipeline configured via `.along/orchestration/<profile>.yaml`:
1. Selecting any configured, reliable agent harness (`claude-code`, `codex`, `opencode`, `pi`, etc.) and model per stage from outside the harness.
2. Passing natural-language verification goals to a chosen harness/model stage to compile or update deterministic `scenario.yaml` via the standard `along-webdev` skill.
3. Executing deterministic `along webdev run` or live `along webdev session` stages, routing evidence/failures into downstream decision or remediation stages (potentially on a different runtime/model), and coordinating live/interactive `wait_for_user` (`needs-input`) transitions cleanly.

## Requirements

- REQ-1: `alongkit.orchestration_profiles` MUST support declarative pipeline stages and WebDev verification roles (`verifier` / `webdev` stage config specifying `runtime`, `model`, `mode: headless|headed|live`, and `timeout`) in `.along/orchestration/<profile>.yaml` without hardcoding any specific model vendor or local LLM assumption.
- REQ-2: `alongkit.orchestrator` (`along orchestrate`) MUST support invoking a configured external harness + model from the CLI to translate natural-language test prompts into validated `webdev` scenarios via the standard `along-webdev` skill and execute downstream `along webdev` steps as deterministic pipeline stages.
- REQ-3: Orchestrated WebDev pipelines MUST integrate cleanly with live/interactive mode (`along webdev session` and `wait_for_user`), surfacing `needs-input` handoffs or interactive browser sessions when configured and failing fast in unattended autonomous runs.

## Acceptance Criteria

- [ ] Declarative orchestration schema supports configurable per-stage harness/model selection for WebDev verification pipelines.
- [ ] `along orchestrate` can drive NL-to-scenario compilation through a configured harness runtime followed by `along webdev` execution and failure/decision routing across stages.
- [ ] Live/interactive WebDev mode (`session` / `wait_for_user`) coordinates cleanly with orchestrator state transitions (`needs-input` / headed live handoff).
- [ ] Hermetic unit tests in `tests/` and documentation in `docs/` are updated and passing.
