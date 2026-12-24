---
protocol: along
protocol_version: "4.9.1"
slug: local-llm-substrate-env-config
type: feat
status: cancelled
completed: 2026-12-06
priority: high
created: 2026-11-22
updated: 2026-12-06
agent: antigravity
tags: [llm, openai-compatible, fallback, config, harness]
blocked_by: []
related: [feat--runtime-integration-tests-local-llm, feat--pi-harness-support]
parent: feat--local-llm-runtime-harness
---

# Generic OpenAI-Compatible LLM Endpoint & System Fallback Client

## Problem

Along executes primary engineering workflows and skills (`along-*`) inside external or embedded agent harnesses (Antigravity, Claude Code, Codex, OpenCode, Pi). However, the system also plans optional local or self-hosted LLM usage for two vendor-neutral purposes:
1. Providing a standard OpenAI-compatible endpoint configuration (`.env` / environment variables) that can be passed directly to open-source agent harnesses (`pi`, `opencode`) so local models execute the exact same `along-*` skills without custom per-skill LLM glue.
2. Providing a minimal, zero-dependency OpenAI-compatible HTTP client (`alongkit.llm`) exclusively as a general-purpose fallback for critical system tasks when no interactive harness turn is active, without hardcoding any vendor binary (`llama-server`), local folder layout, or model name.

## Requirements

- REQ-1: Along MUST support vendor-neutral OpenAI-compatible endpoint configuration via environment variables / `.env`:
  - `ALONG_LLM_BASE_URL` (falling back to `OPENAI_BASE_URL`, e.g. `http://127.0.0.1:8080/v1` or `http://127.0.0.1:11434/v1`).
  - `ALONG_LLM_API_KEY` (falling back to `OPENAI_API_KEY`, optional for local unauthenticated servers).
  - `ALONG_LLM_MODEL` (target model identifier, e.g. `local` or provider model ID).
  - `ALONG_LLM_TIMEOUT` (request timeout in seconds).
- REQ-2: Along MUST provide a small stdlib-only module `alongkit.llm` implementing standard `/v1/chat/completions` (and health/models probe) strictly as a reusable system-level fallback, with zero domain-specific logic (no WebDev compilers, no regex NLP, no hardcoded `llama.cpp` PowerShell scripts or directory paths).
- REQ-3: `.env` MUST remain gitignored and `.env.example` MUST document only vendor-neutral `ALONG_LLM_*` variables.

## Acceptance Criteria

- [x] Cancelled: Along delegates LLM/harness provisioning to the operator's orchestration configuration without local-LLM substrate requirements.
