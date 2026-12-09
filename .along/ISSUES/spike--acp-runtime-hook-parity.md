---
protocol: along
protocol_version: "4.9.1"
slug: acp-runtime-hook-parity
type: spike
status: open
priority: high
created: 2026-12-09
updated: 2026-12-09
agent: claude-code
tags: [acp, runtime, hooks, spike]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: [feat--acp-runtime-bridge, spike--headless-runtimes-on-linux]
plan_status: approved
---

# ACP adapters: do native hooks, permissions and usage survive (agy, claude-agent-acp, codex-acp, opencode)

## Problem

`ADR-2026-12-09--acp-first-runtime-bridge` makes an ACP client the default runtime transport, including
Claude Code and Codex through adapters, on one condition: Along gates are enforced by each runtime's native
hooks, so those hooks must still fire when the runtime is driven over ACP. ACP itself has no hooks, and
`session/request_permission` is optional for the agent. The Claude Agent SDK may not load settings files
unless `settingSources` is set, and it is unknown how `claude-agent-acp` configures it.

Known so far (2026-12-09, Windows): `agy acp` (Antigravity ACP Server 1.5.27) answers `initialize` and
`session/new` with `loadSession`, session `resume`, `close`, `load`, `list`, `fork`, HTTP MCP, a model list
and `_meta.antigravity.systemPrompt.append`. `agy -p --output-format json` works with piped stdout. This
contradicts the 2026-10 verdict of `spike--headless-runtimes-on-linux` that Antigravity has no headless CLI.

## Requirements
- REQ-1: For `agy acp`, `claude-agent-acp`, `codex-acp` and `opencode acp`, the spike MUST record whether
  the runtime's Along hooks fire (a ledger event appears in `.along/.session/<slug>/events.jsonl`) and
  whether a PreToolUse deny blocks the tool call, using one harmless prompt per runtime.
- REQ-2: The spike MUST record which tool calls arrive as `session/request_permission`, which ACP modes
  exist (`session/set_mode`), whether token usage is reported, and whether `session/resume` restores
  context after the bridge process restarts.
- REQ-3: The spike MUST record the result on Windows and on Linux (container image of
  `feat--isolated-environment-docker`), including headless auth for `agy`.
- REQ-4: The spike MUST end with a per-runtime verdict (ACP adapter / native bridge / one-shot fallback)
  that `feat--acp-runtime-bridge` uses as its rollout order.

## Acceptance Criteria
- [ ] A result table per runtime and OS covering hooks, deny, permission requests, modes, usage, resume and auth.
- [ ] Probe scripts committed under `tests/` or `scripts/` as reusable conformance checks (no secrets, hermetic where possible).
- [ ] Verdict and rollout order written into `feat--acp-runtime-bridge`; ADR amended or superseded if a runtime needs a native bridge.
