---
protocol: along
protocol_version: "4.9.1"
slug: acp-runtime-hook-parity
type: spike
status: in-progress
priority: high
created: 2026-12-09
updated: 2026-12-14
agent: claude-code
tags: [acp, runtime, hooks, spike]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [bug--init-relative-hook-command, bug--codex-hooks-not-enforced]
related: [feat--acp-runtime-bridge, spike--headless-runtimes-on-linux]
plan_status: approved
verify: {tests: affected, reason: Spike changes only the hand-run ACP probe and its hermetic test; run tests for the touched files}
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

## Results: Windows (2026-12-12)

Probe: `tests/conformance/acp_probe.py`, throwaway repo from `acp_probe.py setup` (no project hooks; the
runtimes use the global hooks of the Along install). Redacted traffic in `tests/fixtures/acp/<runtime>/`.

| Dimension | agy 1.5.27 | opencode 2.4.2 | codex-acp 2.14.0 | claude-agent-acp 0.117.1 |
| :--- | :--- | :--- | :--- | :--- |
| Hooks fire over ACP | yes (`edit` events) | yes (`edit` events) | no events (also none natively) | yes (`edit` events) |
| Session key in ledger | `antigravity--<ACP sessionId>` | `opencode--<ACP sessionId>` | n/a | `claude--<ACP sessionId>` |
| PreToolUse deny (`deny`) | denied (`projection_protection`) | denied | not denied, projection edited | denied (`projection_protection`); agent ran `along gates ack` |
| Stop gates | not seen | surface as JSON-RPC `-32603` on `session/prompt` | n/a | `test_before_stop` and `unresolved_gate_denial` fed back to the agent, which ran `along test` / `along gates ack` and ended `end_turn` |
| `session/request_permission` | shell calls (`allow_once`/`reject_once`), also from subagent | none | none (mode `agent`) | shell calls (`allow_once`/`reject_once`), also from subagent; edits auto-allowed in mode `auto` |
| Modes | default, accept-edits, auto, plan | via config option `mode` | read-only, workspace-write, agent, agent-full-access | default, acceptEdits, plan, auto, bypassPermissions |
| Token usage | `usage_update` + prompt result | yes | `usage_update` + prompt result | `usage_update` + prompt result, per-model breakdown |
| Cancel | `cancelled` | `cancelled` | `cancelled` | `cancelled` |
| Resume after restart | `session/resume`, context kept | same | same | same |
| Subagent visible | `invoke_subagent` + its tool calls | `think: subagent` + its tool calls | start/wait/complete only | `think` + its tool calls; run then broke on a llama.cpp chat-template error (`Unexpected item type in content`), a local-model limit, not ACP |
| Auth | cached login | provider per model; default `llamacpp/local` needs a running llama.cpp server, set `--model` | ChatGPT login; adapter sends account e-mail in `_auth/status_update` | no login needed: `ANTHROPIC_BASE_URL` + token to the local llama.cpp server (Anthropic Messages API, model `local` = Qwen3.8-27B); the subscription login only fails because the host agent's environment leaked into the adapter (fixed in the probe) |

Findings outside the ACP question, filed separately:
- `bug--codex-hooks-not-enforced`: no Along gate is enforced in Codex, natively or over ACP.
- `bug--init-relative-hook-command`: `along init` writes project hooks calling `scripts/along_hook.py`, which
  blocks every prompt in a consumer repo.
- `bug--gate-issue-prefix-missing-spike` (fixed in `3e3205d5`): gates ignored spike issues.
- Agents follow `AGENTS.md` over ACP: Codex and agy refused to edit while the probe issue had
  `plan_status: needs-approval`, although the session binding was approved.

Claude column measured on the local llama.cpp model (`D:\Tools\LlamaCPP` profile `qwen38`, `Set-ClaudeEnv`), so the runtime works without any vendor login. Fixtures are compacted: runs of text chunks of one kind merge into one line with a `chunks` count.

Open: Linux runs (Step 3), verdict (Step 4).

## Acceptance Criteria
- [ ] A result table per runtime and OS covering hooks, deny, permission requests, modes, usage, resume and auth.
- [ ] Probe scripts committed under `tests/` or `scripts/` as reusable conformance checks (no secrets, hermetic where possible).
- [ ] Verdict and rollout order written into `feat--acp-runtime-bridge`; ADR amended or superseded if a runtime needs a native bridge.
