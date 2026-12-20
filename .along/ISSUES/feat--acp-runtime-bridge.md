---
protocol: along
protocol_version: "4.9.1"
slug: acp-runtime-bridge
type: feat
status: in-progress
priority: high
created: 2026-12-09
updated: 2026-12-20
agent: claude-code
tags: [acp, runtime, bridge, orchestrator, events, antigravity]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [debt--unified-repo-config-yaml, feat--repo-test-along-home, bug--linux-container-acp-hook-gaps, bug--codex-acp-headless-gaps, feat--harness-config-only-routing]
related: [debt--docker-config-and-env-file, spike--acp-runtime-hook-parity, bug--orchestration-runner-reliability, task--orchestration-runner-reliability-followup, feat--explicit-runtime-config-and-cli, feat--agent-execution-gate-telegram, feat--run-telemetry-projection, feat--orchestrator-delegated-subagents, feat--autonomous-multi-runtime-mvp]
plan_status: approved
---

# ACP runtime bridge and unified run event model

## Problem

Every runtime is launched as a one-shot headless CLI whose output is parsed only after exit; each adapter
re-implements JSONL parsing with inconsistent usage keys, there is no per-message or tool event model, no
session resume, no live view, and permissions are bypassed by flags. Antigravity has no orchestrator runner
at all (not in `RUNNER_MAP` / `ORCHESTRATOR_RUNTIMES`; `runner/antigravity.py` launches the IDE binary).
`ADR-2026-12-09--acp-first-runtime-bridge` decides an ACP-shaped event model and one ACP client bridge as
the default transport.

Reference design: bb (`get-bb/bb`, MIT) normalizes providers behind a provider bridge protocol
(`docs/provider-bridge-protocol.md`): capability handshake (fork, session restore, who enforces approvals,
steer mode), an assembler that mints all turn and item ids, per-thread sequence numbers with
compare-and-swap state, interaction requests with explicit withdrawal, and recorded NDJSON traffic for
per-provider conformance tests.

## Requirements
- REQ-1: A versioned run event schema MUST define run, turn and item events (message, tool call, plan,
  file change, permission request, question, usage, error) following ACP `session/update` vocabulary, with
  one run id and a per-run monotonically increasing `seq`; stage events of `PipelineOrchestrator` /
  `CrossRuntimeOrchestrator` MUST be expressed in it.
- REQ-2: An ACP client bridge (Python, `agent-client-protocol` SDK, stdio JSON-RPC) MUST implement
  `initialize`, `session/new` (cwd, MCP servers, appended system prompt for the Along brief),
  `session/prompt`, `session/cancel`, `session/load` / `resume` when advertised, and map `session/update`
  to the run event schema; it MUST record the capability handshake in the run record.
- REQ-3: The bridge MUST persist an append-only transcript per run and stream events to the daemon
  incrementally, so the dashboard and the Telegram card see progress during a stage.
- REQ-4: `session/request_permission` and agent questions MUST be routed into the same file-based
  escalation channel used by hook escalations (`feat--agent-execution-gate-telegram`, `ALONG_ESCALATION_DIR`),
  fail-closed on timeout; unattended runs MUST NOT rely on bypass flags where the agent offers ACP modes.
- REQ-5: The bridge MUST set the Along session key and run id in the agent environment before launch, so
  hook ledger events and stream events of the run correlate (`ADR-2026-12-09--run-telemetry-dual-source`).
- REQ-6: Rollout order follows the verdict of `spike--acp-runtime-hook-parity`:
  1. OpenCode (`opencode acp`; requires `@opencode/cli >= 2.3.2` for V2 `along-gates.js` plugin, bridge normalizes Stop `-32603` error);
  2. Claude Code (`npx -y @agentclientprotocol/claude-agent-acp@0.117.1`; requires `python3` resolution in Linux hook commands);
  3. Antigravity (`agy acp`; Windows subscription only, headless Linux `agy 1.5.32` is blocked without Google login and has no local-model path);
  4. Codex (`npx -y @agentclientprotocol/codex-acp@2.14.0`; pre-trusted Windows host hooks and `workspace-write` mode on local endpoints, falling back to `oneshot` `codex exec --dangerously-bypass-hook-trust` on headless Linux/untrusted `CODEX_HOME` until `bug--codex-acp-headless-gaps` and `bug--linux-container-acp-hook-gaps` resolve);
  `pi` (`1.8.0`) has no ACP support and stays on `oneshot` / `pi rpc` (`feat--pi-custom-endpoint-support`).
  One-shot runners stay selectable as a fallback per runtime until that runtime passes conformance.
- REQ-7: Each bridged runtime MUST have a conformance test that replays recorded ACP traffic (NDJSON) and
  asserts the produced run events, with no network and no installed agent.
- REQ-8: Runtime registration MUST be data-driven (runtime name, transport, launch command, preflight
  check), so `ORCHESTRATOR_RUNTIMES`, the runner map and `along config set --runtime` validation come from
  one registry.

## Acceptance Criteria
- [x] Run event schema documented in `docs/` and validated by tests; one run id across daemon, worker and events.
- [ ] `along orchestrate` can run an issue role on OpenCode over ACP with the host-configured inference endpoint end to end, with live events in the dashboard and a persisted transcript.
- [ ] Antigravity (`agy acp`) passes the same run as a manual check on the Windows host (no Docker run until a separate key exists).
- [x] A permission request from an ACP agent appears as an escalation file and is answered through the same channel as hook escalations.
- [x] Resume of an interrupted ACP run continues the agent session when the runtime advertises resume.
- [x] Conformance replay tests pass for every bridged runtime; one-shot fallback still selectable.
- [x] Automated tests passing (`python .along/scripts/test.py -q`; `ALONG_NO_XDIST=1` `along wrap --keep-open` passed full suite, 2787 items collected; prior 32-worker run was 2754 passed, 32 skipped, 1 xdist timing flake in `test_doctor_git_budget.py::test_budget_circuit_breaker` which passed standalone 5/5).

## Coordination
- `feat--explicit-runtime-config-and-cli` (in progress) validates `--runtime` against
  `ORCHESTRATOR_RUNTIMES` and runs preflight through `RUNNER_MAP[runtime].default_binary`. REQ-8 replaces
  both with the registry; keep that plan's helpers as the single call sites so the switch is local.
- Native bridges (Claude Agent SDK, `codex app-server`, `pi --mode rpc`) are added only per the gaps
  listed in the ADR, as separate issues.

## Open Questions (Post-Spike Review, `2026-12-17`)
- **Q1 (Codex headless/Linux transport)**: Keep `oneshot` fallback (`codex exec --dangerously-bypass-hook-trust`) initially for headless Linux / untrusted `CODEX_HOME`, or pull `bug--codex-acp-headless-gaps` ahead of enabling Codex ACP in `AcpBridge`?
- **Q2 (Local-test infrastructure)**: Should bridge conformance / Docker integration tests wait for `feat--repo-test-along-home` (`tests/along-home/`) and `bug--linux-container-acp-hook-gaps` before enabling Docker/Linux test targets, while replay NDJSON unit tests run offline immediately?
- **Q3 (Sibling follow-up)**: Confirm status of `task--orchestration-runner-reliability-followup` (coord with `feat--explicit-runtime-config-and-cli`, already done) and live Windows dashboard cancel test before or alongside `feat--acp-runtime-bridge`.

## Open questions (plan revision 2, 2026-12-17)
- Proposed answers in `plan.md`: Q1 Codex defaults to `oneshot` except where hooks are trusted; Q2 replay tests run offline now, new recordings and Docker targets wait for the blockers above; Q3 the follow-up only needs the manual Windows cancel check (Order 22, soft prerequisite).
- New: the acceptance criterion "run an issue role on Antigravity through `agy acp` end to end" conflicts with the spike (agy works only on Windows with a subscription login). Proposed: run the end-to-end check on `opencode` with host local inference, keep `agy` as a Windows manual check, and drop "(Antigravity first)" from the title.
