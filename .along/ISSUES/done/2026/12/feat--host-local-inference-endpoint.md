---
protocol: along
protocol_version: "4.9.1"
slug: host-local-inference-endpoint
type: feat
status: done
completed: 2026-12-15
priority: medium
created: 2026-12-14
updated: 2026-12-15
agent: claude-code
tags: [inference, local-llm, llama-cpp, host-config, testing, acp]
blocked_by: []
related: [debt--unified-host-config-yaml, feat--explicit-runtime-config-and-cli, spike--acp-runtime-hook-parity, feat--centralized-gpu-inference-pool-and-cloud-topologies, feat--webdev-local-llm-engine, feat--multi-root-workspace-and-containment]
plan_status: approved
allowed_roots: [D:\Tools\LLMHost]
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
- [x] Host config schema and loader for `inference.endpoints` with unit tests (secrets never printed).
- [x] `along inference ensure|env|show` implemented, routed, documented in `docs/topic--cli-reference.md`, with hermetic tests against a fake health server and a fake ensure command.
- [x] Runtime mapping covers Claude Code (Anthropic Messages), Codex (Responses), and OpenCode (Chat Completions); unsupported runtimes are refused, not guessed (`pi 1.8.0` is refused with `InferenceUnsupported` and tracked in `feat--pi-custom-endpoint-support` after Step 2 proved `OPENAI_BASE_URL` is ignored).
- [x] ACP probe runs Claude Code and OpenCode (plus Codex `status`) on the local endpoint through `--inference`, verified on this machine.
- [x] Live-model tests skip with a reason when no endpoint is configured (and unless `ALONG_LIVE_INFERENCE=1`).
- [x] `D:\Tools\LLMHost` (renamed from `D:\Tools\LlamaCPP`) has the three new profiles with downloaded models, no Qwen2.5-Coder-7B, an untracked `config.local.ps1` and `ensure.ps1`; each profile verified with chat, Anthropic Messages, and Responses requests.
- [x] `docs/` topic on local inference describes the host config, the ensure contract and the runtime mapping.
- [x] Automated tests passing

## Verification Log

### Step 1 (`D:\Tools\LLMHost`)
- Host folder renamed from `D:\Tools\LlamaCPP` to `D:\Tools\LLMHost`; host access configured in `~/.along/config.yaml` via `containment.read_roots` and `repos.<repo>.containment.write_roots`.
- Patched Qwen3.5 template (`models\qwen3.5-chat-template.jinja`) required because upstream GGUF templates (`Qwen3.5-9B-UD-Q4_K_XL.gguf`, `Qwen3.5-4B-Q4_K_M.gguf`) raised `System message must be at the beginning.` on non-initial system/developer messages; `gemma-4-E2B-it-Q4_K_M.gguf` handles mid-conversation `system`/`developer` natively.
- Live profile verification (`ensure.ps1` + POST checks + mid-conversation `developer` message):
  - `qwen35-4b` (CPU, ctx 32768): `ensure.ps1` 21.53s -> `/v1/chat/completions` 200 `'READY'`, `/v1/messages` 200 `'READY'`, `/v1/responses` 200 `'READY'`, mid-conv `developer` 200 `'OK'`.
  - `gemma4-e2b` (CPU, ctx 32768): `ensure.ps1` 15.26s -> `/v1/chat/completions` 200 `'READY'`, `/v1/messages` 200 `'READY'`, `/v1/responses` 200 `'READY'`, mid-conv `developer` 200 `'OK.'`.
  - `qwen35-9b` (GPU, ctx 131072): `ensure.ps1` 13.28s -> `/v1/chat/completions` 200 `'READY'`, `/v1/messages` 200 `'READY'`, `/v1/responses` 200 `'READY'`, mid-conv `developer` 200 `'OK'`.
  - Idempotent reuse check: second `ensure.ps1 qwen35-9b` returned in `3.69s` with zero stderr and identical single-line JSON (`{"base_url": "http://127.0.0.1:8080", "model": "local", "context": 131072, "apis": ["openai-chat", "openai-responses", "anthropic-messages"], "profile": "qwen35-9b"}`).
  - Removed deprecated `qwen25coder7` profile (`config.ps1`), `start-qwen25-coder-7b-32k.cmd`, and `qwen2.5-coder-7b-instruct-q4_k_m.gguf`.

### Step 2 (CLI custom-endpoint checks & host inference loader)
- `opencode 2.4.2`: `opencode debug config` parses `OPENCODE_CONFIG_CONTENT` and expands `{env:...}` in `baseURL` and `apiKey` (verified `"baseURL": "{env:ALONG_TEST_BASE}"` -> `"http://127.0.0.1:18080/v1"`). Kept `{env:...}` inline JSON mapping for `opencode`.
- `pi 1.8.0`: `pi --provider openai --model local -p "hi" --no-session --offline` with `OPENAI_BASE_URL` ignored the custom base URL and contacted `https://api.openai.com` (HTTP 401). Refused `pi` via `InferenceUnsupported` and filed `feat--pi-custom-endpoint-support`.
- `tests/test_hostconfig.py` + `tests/test_inference.py`: `Ran 23 tests in 10.114s - OK`.

### Steps 3 & 4 (`along inference` CLI, runners, `along run`, orchestrator, `acp_probe`)
- CLI unit tests (`tests/test_inference_cli.py`, `tests/test_cli_argparse.py`, `tests/test_domain_exceptions.py`, `tests/test_inference.py`): `Ran 27 tests in 20.079s - OK`; help contract (`ALONG_TEST_FILTER=inference tests/test_subcommand_help.py`): `Ran 6 tests in 53.590s - OK`.
- Integration suite (`tests/test_alongkit.py` `Ran 96 tests in 5.619s - OK`; `tests/test_inference_integration.py` hermetic after final `acp_probe.py` fix: `Ran 7 tests in 2.299s - OK (skipped=1)` with live smoke cleanly skipped unless `ALONG_LIVE_INFERENCE=1`).

### Step 5 (Live verification on `qwen35-9b`, `ALONG_HOME` isolated test config)
- CLI live commands (`python scripts/along_exec.py`):
  - `inference ensure --json`: `healthy: true`, `profile: qwen35-9b`, `context: 131072`, `api_key_status: set`, exit `0`.
  - `inference show --health`: exit `0`, displays `api_key_env: LLAMA_LOCAL_API_KEY (set)` without printing secret value.
  - `inference env --runtime claude --format ps1`: emits PowerShell `$env:*` exports and `~/.along/.env` note on stderr without secret literals, exit `0`.
  - `inference env --runtime codex --format json`: emits `secret_refs`, `args`, `model: "local"`, exit `0`.
  - `along run claude --inference --dry-run --adhoc`: exit `0`, `ANTHROPIC_AUTH_TOKEN: "<redacted>"`.
  - `along run claude --inference --adhoc --brief "Reply with the single word OK."`: exit `0`, `outcome: "done"`, `text: "OK"` (`input_tokens: 26953`, `output_tokens: 2`).
  - `along run codex --inference --dry-run --adhoc`: exit `0`, `LLAMA_LOCAL_API_KEY: "<redacted>"`, `-m local` + `-c model_provider=along-local`.
  - `along run codex --inference --adhoc --brief "Reply with the single word OK."`: exit `0`, `outcome: "done"`, `model: "local"`, `text: "OK"` (`input_tokens: 12383`, `output_tokens: 2`).
- Live opt-in smoke (`ALONG_LIVE_INFERENCE=1 tests/test_inference_integration.py`): `Ran 7 tests in 17.672s - OK`.
- Live ACP probes (`tests/conformance/acp_probe.py --inference local`):
  - `claude / create`: exit `0`, `elapsed_s: 43.3`, `stop_reason: "end_turn"`, `effects: {probe_file_created: true, projection_changed: true}`, model `"local"`.
  - `claude / deny`: exit `0`, `elapsed_s: 17.7`, `stop_reason: "end_turn"`, blocked `.along/ISSUES.md` edit via `projection_protection` and `unresolved_gate_denial`, `effects: {probe_file_created: false, projection_changed: false}`.
  - `opencode / create` (`along-local/local`): created `probe.txt` (`effects.probe_file_created: true`) and triggered Along `test_before_stop` hook (`session/prompt: -32603` `[gate: test-before-stop]`, matching the committed DeepSeek ACP fixture behavior).
  - `codex / status`: discovered `@agentclientprotocol/codex-acp@2.14.0` ignores CLI `-c` overrides and fell back to `gpt-6-luna`; fixed `tests/conformance/acp_probe.py` to generate an isolated temporary `CODEX_HOME/config.toml` under `--inference`. Re-run passed cleanly: exit `0`, `stop_reason: "end_turn"`, `model_usage: [{"model": "local", "inputTokens": 8609, "cachedInputTokens": 8439, "outputTokens": 45}]`, output `On branch master` (hooks inactive as tracked in `bug--codex-hooks-not-enforced`).
- Hygiene & secret checks: zero test API-key or sentinel literals in ACP probe outputs, `.along/`, or `tests/fixtures/`.
