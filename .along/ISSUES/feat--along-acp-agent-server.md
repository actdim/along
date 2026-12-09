---
protocol: along
protocol_version: "4.9.1"
slug: along-acp-agent-server
type: feat
status: open
priority: low
created: 2026-12-09
updated: 2026-12-09
agent: claude-code
tags: [acp, integration, future]
blocked_by: [feat--acp-runtime-bridge]
related: [feat--orchestrator-delegated-subagents]
---

# Along as an ACP agent for editors and agent IDEs (future)

Deferred: not scheduled; revisit after `feat--acp-runtime-bridge` ships.

## Problem

ACP clients (Zed, JetBrains, Neovim, Emacs, VS Code extensions, and agent IDEs such as bb) can drive any
agent that speaks ACP. If the Along orchestrator spoke ACP as an agent, these clients could start Along
issue runs and pipelines directly, without a dedicated integration per editor.

## Requirements
- REQ-1: An `along acp` stdio server MUST map `session/prompt` to an issue run or pipeline, stream run
  events as `session/update`, and surface plan approval and escalations as `session/request_permission`.
- REQ-2: It MUST reuse the run event schema of `feat--acp-runtime-bridge`, keep all gates in force, and
  register in the ACP registry only after auth requirements are met.

## Acceptance Criteria
- [ ] Zed (or another ACP client) runs an Along issue run and approves its plan through ACP.
- [ ] Automated tests passing.
