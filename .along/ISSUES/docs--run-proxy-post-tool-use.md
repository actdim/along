---
protocol: along
protocol_version: "4.9.1"
slug: run-proxy-post-tool-use
type: docs
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [docs, cli, run]
blocked_by: []
related: []
---

# CLI reference promises a PostToolUse step that along run lacks

## Problem
`docs/topic--cli-reference.md` says that `along run <cmd>` goes through the `PreToolUse` / `PostToolUse` pipeline. The `run` branch of `scripts/along_hook.py` evaluates one `PreToolUse` event and starts the command; no `PostToolUse` event follows. Files that the command changed are therefore not recorded in the way the text implies.

## Requirements
- REQ-1: `along run` MUST evaluate a `PostToolUse` event after the command, or `docs/topic--cli-reference.md` MUST describe the `PreToolUse` step only.

## Acceptance Criteria
- [ ] Text and behaviour of `along run` agree, and a test covers the chosen behaviour.
- [ ] Automated tests passing
