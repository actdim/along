---
protocol: along
slug: acp-first-runtime-bridge
type: decision
title: "ACP-shaped run events and ACP client as the default runtime transport"
date: 2026-12-09
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-09--acp-first-runtime-bridge - ACP-shaped run events and ACP client as the default runtime transport

- Date: 2026-12-09
- Status: accepted
- Context: Runners launch each agent CLI one-shot (claude -p --output-format json, codex exec --json, opencode run, pi -p, dsh --json) and buffer all output until exit: no live progress, agent transcripts are not persisted, there is no session resume, and permissions are bypassed by flags. Each adapter re-implements JSONL parsing. ACP (Agent Client Protocol, JSON-RPC 2.0 over stdio) is spoken natively by Antigravity (agy acp), OpenCode, Kimi, Copilot CLI and Gemini CLI, and through maintained adapters by Claude Code (claude-agent-acp), Codex (codex-acp) and Pi (pi-acp). ACP has no hook interception and session/request_permission is optional for the agent, so it cannot enforce gates. bb (get-bb/bb) uses native bridges for Claude, Codex and Pi and ACP for everything else, behind one normalized bridge protocol. An agy acp handshake on Windows (2026-12-09) returned session resume, load, fork and list, model selection and HTTP MCP.
- Decision: (1) The internal run event model follows the ACP vocabulary (session, turn, session/update items, permission request) with one run id and a per-run monotonically increasing sequence number. (2) Agent runtimes are launched through one ACP client bridge by default, including Claude Code and Codex through their ACP adapters, provided spike--acp-runtime-hook-parity confirms that native hooks fire under the adapters. (3) A native bridge (Claude Agent SDK, codex app-server, pi rpc) is added only for a documented gap: hooks not loaded, per-call permission control required, or adapter lag. (4) Gate enforcement stays in each runtime native hooks; ACP permission requests are routed into the same escalation channel as hook escalations. (5) Antigravity runs through agy acp; this replaces the verdict of spike--headless-runtimes-on-linux that ruled Antigravity out as GUI-only.
- Consequences: One client covers every runtime and replaces per-adapter output parsing; live events, transcripts, resume and approvals become available everywhere. The bridge is an async JSON-RPC client with session lifecycle, more code than Popen plus communicate. Correct enforcement still depends on native hooks, so hook parity per runtime must be verified before switching it. Adapter maturity (especially on Windows) becomes a dependency; one-shot runners stay as a fallback until each runtime passes conformance tests.
