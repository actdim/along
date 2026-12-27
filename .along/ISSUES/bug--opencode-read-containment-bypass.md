---
protocol: along
protocol_version: "4.9.1"
slug: opencode-read-containment-bypass
type: bug
status: open
priority: high
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [hooks, opencode, containment, security]
blocked_by: []
related: []
plan_status: needs-approval
---

# OpenCode read and grep calls skip workspace containment

## Problem
Through the installed OpenCode plugin, `read` of `~/.ssh/id_rsa` and `grep` in `~/.aws` are allowed. `glob`, `list`, `edit` and `write` on such paths are denied, and other adapters deny the read too.

Reproduction (5.0.0): load `~/.config/opencode/plugins/along-gates.js`, call its `execute.before` hook with tool `read` and `{filePath: "~/.ssh/id_rsa"}` (expanded). No error is thrown.

Cause: the plugin sends tool arguments as `tool_args` (`scripts/alongkit/hooks/opencode_plugin.js:211`). `hookpreflight._tool` (`scripts/alongkit/hookpreflight.py:123`) reads only `tool_input`, `input` and `toolCall`, so it sees no path, falls back to the project folder and answers "workspace read, allow" before containment runs. `_PATH_KEYS` also lacks OpenCode's `filePath`.

## Requirements
- REQ-1: `hookpreflight` MUST read tool arguments from `tool_args` when `tool_input` and `input` are absent.
- REQ-2: `hookpreflight` MUST recognise `filePath` as a target path key.
- REQ-3: `hookpreflight` MUST pass a read or search call to the full pipeline when the call carries arguments but no target path is recognised.

## Acceptance Criteria
- [ ] A test drives the OpenCode plugin payload shape: `read` and `grep` on a credential store are denied.
- [ ] `read` of a file inside the workspace is still answered by the preflight.
- [ ] Automated tests passing
