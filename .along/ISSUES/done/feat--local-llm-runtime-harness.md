---
protocol: along
protocol_version: "4.9.1"
slug: local-llm-runtime-harness
type: feat
status: cancelled
completed: 2026-12-06
priority: high
created: 2026-11-22
updated: 2026-12-06
agent: antigravity
tags: [epic, harness, local-llm, openai-compatible, pi, opencode, testing]
blocked_by: []
related: [feat--autonomous-multi-runtime-mvp, feat--agent-run-protocol-and-observability, feat--pi-harness-support]
---

# Epic: OpenAI-Compatible Local LLM Endpoint & Open-Source Skill Harness

## Problem

Along skills (`along-*`) and mechanical hooks (`PreToolUse`, `PostToolUse`, `Stop`) are designed to execute inside LLM-powered agent harnesses (`AGENTS.md` + `SKILL.md`). Previously drafted local-LLM tickets mistakenly coupled local inference to domain-specific subsystems (such as a custom WebDev NL compiler, hardcoded `llama-server` PowerShell scripts, and bespoke Python micro-agents).

Instead, local/self-hosted LLM support must follow two clean principles:
1. **Zero per-skill LLM logic**: Local models execute the exact same `along-*` skills and respect the exact same mechanical gates through an embedded/lightweight open-source agent harness (`pi` or `opencode`) pointed at a generic OpenAI-compatible endpoint.
2. **Generic OpenAI-compatible fallback**: Any direct Python LLM access in Along is limited to a single vendor-neutral OpenAI-compatible endpoint client (`alongkit.llm`) used strictly as a system fallback for critical tasks.

## Work Packages

| Package | Slug | Priority | Description |
| --- | --- | --- | --- |
| WP-1 | `feat--local-llm-substrate-env-config` | High | Vendor-neutral OpenAI-compatible endpoint config (`ALONG_LLM_*`) and stdlib fallback client (`alongkit.llm`). |
| WP-2 | `feat--pi-harness-support` | High | Lightweight embeddable open-source harness (`pi-coding-agent`) integration: installer, `SKILL.md`, hooks, and `PiRunner`. |
| WP-3 | `feat--runtime-integration-tests-local-llm` | High | Opt-in E2E integration tests running real CLI harnesses (`pi`, `opencode`, `codex`) against any OpenAI-compatible endpoint. |

## Requirements

- REQ-1: Local/custom LLMs MUST connect via a standard OpenAI-compatible `/v1` endpoint configuration (`ALONG_LLM_BASE_URL`, `ALONG_LLM_API_KEY`, `ALONG_LLM_MODEL`) without hardcoding vendor binaries or host paths.
- REQ-2: Local LLMs MUST execute standard `along-*` skills (including `along-webdev`, `along-team`, `along-wrap`) via an integrated open-source harness (`pi` / `opencode`) rather than bespoke skill-specific LLM wrappers.
- REQ-3: Opt-in E2E integration tests MUST verify real harness tool execution and mechanical gate pass/denial against the configured OpenAI-compatible endpoint.

## Acceptance Criteria

- [x] Cancelled: local-LLM-specific requirements retired in favor of general harness orchestration (`feat--pi-harness-support`, `feat--orchestrator-webdev-pipeline`).
