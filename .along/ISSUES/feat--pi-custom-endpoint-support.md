---
protocol: along
protocol_version: "4.9.1"
slug: pi-custom-endpoint-support
type: feat
status: open
priority: medium
created: 2026-12-15
updated: 2026-12-15
agent: antigravity
tags: [inference, pi, runner]
blocked_by: []
related: [feat--host-local-inference-endpoint]
---

# Support custom local endpoints for Pi runner

## Context

Empirical verification during `feat--host-local-inference-endpoint` showed that installed `pi` (`1.8.0`) ignores `OPENAI_BASE_URL` when invoked with `--provider openai --model local -p "hi" --no-session --offline`, hitting `https://api.openai.com` instead (HTTP 401 invalid API key). Per Pi documentation (`llama-cpp.md` / `models.md`), Pi routes local/custom OpenAI-compatible endpoints via `models.json` or `LLAMA_BASE_URL` / provider configuration rather than `OPENAI_BASE_URL`.

## Requirements

- REQ-1: `alongkit.inference.runtime_launch` MUST configure Pi via Pi's supported custom provider mechanism (`models.json` in a run-scoped `PI_CODING_AGENT_DIR` or `LLAMA_BASE_URL` + provider config) without mutating the user's global `~/.pi/agent/models.json`.
- REQ-2: Secret values resolved from `api_key_env` MUST remain redacted in `Launch`, dry-run output, transcripts, and temporary config files.

## Acceptance Criteria

- [ ] `along inference env --runtime pi` and `along run pi --inference` route requests to the configured local endpoint instead of `api.openai.com`.
- [ ] Hermetic tests cover generated Pi provider configuration and secret redaction.
- [ ] Live `pi` invocation against a local llama.cpp endpoint succeeds without OpenAI credentials.
