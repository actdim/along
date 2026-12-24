---
protocol: along
protocol_version: "4.9.1"
slug: codex-acp-headless-gaps
type: bug
status: done
completed: 2026-12-20
priority: high
created: 2026-12-17
updated: 2026-12-20
agent: antigravity
tags: [codex, acp, hooks, inference, docker]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [debt--compose-style-env-references, feat--repo-test-along-home, bug--linux-container-acp-hook-gaps, debt--docker-config-and-env-file]
related: [spike--acp-runtime-hook-parity, feat--acp-runtime-bridge, feat--harness-config-only-routing]
plan_status: approved
---

# codex-acp skips untrusted or isolated hooks.json and breaks on local Guardian Review and Docker bwrap

## Problem

Measured during `spike--acp-runtime-hook-parity` (`@agentclientprotocol/codex-acp@2.14.0`, bundled `codex-cli 0.176.1`):

1. Codex `0.172+` skips `hooks.json` unless `hooks.state.<key>.trusted_hash` is recorded in `config.toml` via interactive `/hooks`. `codex-acp` `_codex/hooks/list` filters on `hook.source === "sessionFlags"` and cannot list or trust user hooks (`"source": "user"` in `~/.codex/hooks.json`), and `codex-acp` has no `--dangerously-bypass-hook-trust` CLI flag.
2. When Along/probe launches `codex-acp` with an isolated `CODEX_HOME` (e.g. `acp_probe.py --inference local`), `CODEX_HOME` contains only `config.toml` with no `hooks.json` and no trust state, so all Along hooks are skipped (`hook_events: []`).
3. Default ACP mode `agent` ("Auto review") triggers Codex Guardian Review, which sends `response_format`/`json_schema` alongside `tools` to the Responses API and fails with HTTP 400 (`Cannot use response_format or json_schema with tools.`) on `llama.cpp` (`local`), blocking tool execution unless `mode` is set to `workspace-write`.
4. On Linux inside standard unprivileged Docker containers (`security_opt: no-new-privileges:true`), `codex-acp` `workspace-write` invokes bundled `bwrap`, which fails on every tool call (`bwrap: No permissions to create a new namespace`, requiring `kernel.unprivileged_userns_clone=1`).

## Requirements
- REQ-1: `AcpBridge` / `AcpRunner` for Codex MUST configure `mode: workspace-write` (not `agent` Auto review) when running against local OpenAI-compatible inference endpoints that reject `response_format` + `tools`.
- REQ-2: Codex ACP runs MUST either provision trusted hook configuration (`sessionFlags` or `codex_hooks` / documented trust) or route headless/untrusted Linux Docker runs through the `oneshot` fallback (`codex exec --dangerously-bypass-hook-trust` or `codex app-server` native bridge per `ADR-2026-12-09--acp-first-runtime-bridge`).
- REQ-3: Linux container runs for Codex MUST document or handle unprivileged `bwrap` namespace limits (e.g. `agent-full-access` inside Docker isolation or container userns configuration).

## Open Questions (For Maintainer Review Before Planning)
- **Q1 (Automated hook trust vs fallback)**: For isolated `CODEX_HOME` (`--inference`) and headless Docker, should Along programmatically seed `hooks.state.<key>.trusted_hash` into generated `CODEX_HOME/config.toml` if supported by Codex CLI, or keep `codex exec --dangerously-bypass-hook-trust` / evaluate `codex app-server` native bridge until upstream `@agentclientprotocol/codex-acp` fixes `_codex/hooks/list` (`source === "sessionFlags"`)?
- **Q2 (Docker `bwrap` failure)**: In unprivileged Docker containers (`workspace-write` fails on `bwrap` namespace creation), should containerized Codex runs default to `agent-full-access` relying on OS container + `init-firewall.sh` isolation, or require userns configuration on the container?
- **Q3 (Local inference mode forcing)**: Should `AcpBridge` and `acp_probe` unconditionally set `mode: workspace-write` (bypassing Guardian Review HTTP 400 `response_format` + `tools`) whenever targeting a local OpenAI-compatible inference endpoint?

Proposed defaults (2026-12-17, see `plan.md`): Q1 no trust-hash seeding, one-shot `--dangerously-bypass-hook-trust` on an isolated `CODEX_HOME` carrying Along hooks, Codex over ACP off until upstream fix; Q2 full access only inside the Along container (`ALONG_CONTAINER=1`); Q3 never the ACP `agent` mode. Note: `AcpBridge` / `AcpRunner` do not exist yet (feat--acp-runtime-bridge, Order 23); this issue ships the library contract they consume.

## Acceptance Criteria
- [x] Local inference runs with Codex do not hit Guardian Review HTTP 400 on tool calls. (Verified via unit tests: `test_codex_probe_mode_defaults_to_workspace_write`, `test_sandbox_mode_matrix`; opt-in `ALONG_LIVE_INFERENCE=1` probe not run in this environment.)
- [x] Headless/Docker Codex runs never fail open on Along gates (`projection_protection` enforces or fallback transport is enforced). (Verified via unit tests: `test_codex_isolated_home_lifecycle`, `test_codex_container_sandbox_and_trust_flag`, `test_codex_refuses_without_trust_bypass_flag`, `test_hook_gap_reported_when_tools_without_hooks`; opt-in live/Docker runs not executed in this environment.)
- [x] Automated tests passing (`python .along/scripts/test.py -q`). (Verified by `along wrap` full-suite quality gate.)
