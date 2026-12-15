---
protocol: along
protocol_version: "4.9.1"
slug: host-local-inference-endpoint
type: feat
status: in-progress
priority: medium
created: 2026-12-14
updated: 2026-12-15
agent: claude-code
tags: [inference, local-llm, llama-cpp, host-config, testing, acp]
blocked_by: [feat--multi-root-workspace-and-containment]
related: [debt--unified-host-config-yaml, feat--explicit-runtime-config-and-cli, spike--acp-runtime-hook-parity, feat--centralized-gpu-inference-pool-and-cloud-topologies, feat--webdev-local-llm-engine]
plan_status: approved
allowed_roots: [D:\Tools\LlamaCPP]
---

# Host local inference endpoint

Tests of harness integration (ACP probe, hook parity, webdev scenario authoring) need a live model, but
not a good one. Today they either use fake shims, which never exercise a real runtime, or depend on a
vendor login or paid key. The spike `spike--acp-runtime-hook-parity` showed the way out: Claude Code ran
over ACP on a local llama.cpp server with no login, once its environment pointed at that server. That
environment was set by hand from the operator's own launcher scripts.

Along needs one host-level description of "the local model of this machine" and must know by itself how
to point each supported runtime at it. How the server is started (llama.cpp, Ollama, vLLM, which model,
which GPU) is the host's business: Along only runs the configured `ensure` command and checks health.
The same endpoint serves every place in Along that needs inference: harness tests, the ACP probe,
webdev scenario authoring, and cheap orchestration roles.

Protocol note: "OpenAI-compatible" is not enough by itself. Claude Code speaks the Anthropic Messages
API, Codex the OpenAI Responses API, OpenCode and Pi the OpenAI Chat Completions API. llama-server
serves all three on one port, so the endpoint declares which APIs it serves and Along refuses a runtime
whose API is missing.

## Requirements
- REQ-1: The host config `~/.along/config.yaml` (see `debt--unified-host-config-yaml`) MUST describe local inference endpoints (`inference.endpoints.<name>`: `base_url`, `model`, `context`, `apis`, `api_key_env`, `ensure`, `health_path`) outside every repository, with secrets only referenced by variable name and resolved from the process environment or `~/.along/.env`.
- REQ-2: `along inference ensure [<name>]` MUST return at once when the endpoint answers its health check, otherwise run the configured `ensure` command, wait for health within a timeout, and exit non-zero with the command's output when it does not come up.
- REQ-3: `along inference env --runtime <claude|codex|opencode|pi> [<name>] [--format json|sh|ps1]` MUST print the environment (and for Codex the `-c` overrides) that points that runtime at the endpoint, and MUST refuse with exit code 2 a runtime whose wire API the endpoint does not declare.
- REQ-4: `along inference show` MUST print the resolved endpoints with provenance and without secret values.
- REQ-5: The ACP probe MUST accept `--inference <name>` and launch runtimes through REQ-2 and REQ-3 instead of operator scripts.
- REQ-6: Tests that need a live model MUST be marked as such and skip with a stated reason when no endpoint is configured or it does not come up; the default suite stays hermetic.
- REQ-7: The operator's llama.cpp launcher folder (`D:\Tools\LlamaCPP`, outside this repo) MUST gain profiles for Qwen3.5-9B (GPU, default for tests), Qwen3.5-4B and Gemma 4 E2B (CPU micro models), drop the Qwen2.5-Coder-7B profile, keep machine-specific values (API key, default profile) in an untracked local file, and offer an idempotent ensure script that prints the endpoint as JSON.

## Acceptance Criteria
- [ ] Host config schema and loader for `inference.endpoints` with unit tests (secrets never printed).
- [ ] `along inference ensure|env|show` implemented, routed, documented in `docs/topic--cli-reference.md`, with hermetic tests against a fake health server and a fake ensure command.
- [ ] Runtime mapping covers Claude Code (Anthropic Messages), Codex (Responses), OpenCode and Pi (Chat Completions); unsupported runtimes are refused, not guessed.
- [ ] ACP probe runs Claude Code and OpenCode on the local endpoint through `--inference`, verified on this machine.
- [ ] Live-model tests skip with a reason when no endpoint is configured.
- [ ] `D:\Tools\LlamaCPP` has the three new profiles with downloaded models, no Qwen2.5-Coder-7B, an untracked local config and `ensure.ps1`; each profile verified with a chat request.
- [ ] `docs/` topic on local inference describes the host config, the ensure contract and the runtime mapping.
- [ ] Automated tests passing
