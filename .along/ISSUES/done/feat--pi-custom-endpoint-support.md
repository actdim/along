---
protocol: along
protocol_version: "4.9.1"
slug: pi-custom-endpoint-support
type: feat
status: done
completed: 2026-12-20
priority: medium
created: 2026-12-15
updated: 2026-12-20
agent: antigravity
tags: [inference, pi, runner]
blocked_by: [debt--compose-style-env-references, bug--codex-acp-headless-gaps]
related: [feat--host-local-inference-endpoint, feat--interactive-harness-inference-launch]
parent: feat--harness-config-only-routing
plan_status: approved
---

# Support custom local endpoints for Pi runner

## Context

Empirical verification during `feat--host-local-inference-endpoint` showed that installed `pi` (`1.8.0`) ignores `OPENAI_BASE_URL` when invoked with `--provider openai --model local -p "hi" --no-session --offline`, hitting `https://api.openai.com` instead (HTTP 401 invalid API key). Per Pi documentation (`llama-cpp.md` / `models.md`), Pi routes local/custom OpenAI-compatible endpoints via `models.json` or `LLAMA_BASE_URL` / provider configuration rather than `OPENAI_BASE_URL`.

## Requirements

- REQ-1: `alongkit.inference.runtime_launch` MUST configure Pi via Pi's supported custom provider mechanism (`models.json` in a run-scoped `PI_CODING_AGENT_DIR` or `LLAMA_BASE_URL` + provider config) without mutating the user's global `~/.pi/agent/models.json`.
- REQ-2: Secret values resolved from `api_key_env` MUST remain redacted in `Launch`, dry-run output, transcripts, and temporary config files.

## Coordination & Open Questions (`2026-12-17`)
- Verified during `spike--acp-runtime-hook-parity` (`REQ-6`): `pi` `1.8.0` has no ACP mode (`--mode rpc` is Pi JSON RPC only), so Pi runs strictly through this custom endpoint runner (`PiRunner` / `alongkit.inference`).
- Schema alignment: `api_key_env` in REQ-2 becomes `api_key: "${VAR}"` once `debt--compose-style-env-references` lands.
- **Open Question**: Confirm whether this ticket is implemented standalone right after `debt--compose-style-env-references`, or merged/superseded into `feat--harness-config-only-routing` (which includes `pi` `PI_CODING_AGENT_DIR/models.json`).

Proposed default (2026-12-17, see `plan.md`): standalone child of `feat--harness-config-only-routing` (`parent:` set), implemented after the parent's Phase A; `along inference env --runtime pi` writes non-secret files to `<ALONG_HOME>/inference/pi/<endpoint>/`.

## Acceptance Criteria

- [x] `along inference env --runtime pi` and `along run pi --inference` route requests to the configured local endpoint instead of `api.openai.com`.
- [x] Hermetic tests cover generated Pi provider configuration and secret redaction.
- [x] Live `pi` invocation against a local llama.cpp endpoint succeeds without OpenAI credentials (verified 2026-12-20: `python scripts/along_exec.py run pi --adhoc -p "Reply with OK"` invoked host `ensure.ps1 qwen35-9b` for `http://127.0.0.1:8080`, exited `0`, `outcome: "done"`, `model: "local"`, `text: "OK"`, `input_tokens: 6165`, `output_tokens: 2`, `cost: 0.0`, `run_id: acee7bcfd2484a419b16c891dad9c41a`; `python scripts/along_exec.py run pi --dry-run --adhoc -p "Reply with OK"` confirmed `--provider along-local --model local`, temp `PI_CODING_AGENT_DIR`, `baseUrl: http://127.0.0.1:8080/v1`, `ALONG_LOCAL_INFERENCE_KEY: local-no-key`, and no OpenAI credentials; `inference ensure` + `ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_inference_integration.py -v` in the same session passed `7/7`, `0` skipped, including `test_live_local_inference_smoke`).
