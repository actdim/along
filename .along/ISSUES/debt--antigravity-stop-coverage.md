---
protocol: along
protocol_version: "4.9.1"
slug: antigravity-stop-coverage
type: debt
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [hooks, antigravity, docs]
blocked_by: []
related: []
---

# Antigravity gets no Stop or UserPromptSubmit hook, contrary to the README

## Problem
`README.md` says that `PreToolUse` and `Stop` interception is active in Antigravity. `get_antigravity_hook_manifest` (`scripts/alongkit/hooks/config.py:1012`) registers `PreToolUse` and `PostToolUse` only. The end-of-turn gates (`test_before_stop`, `wrap_before_stop`, the Stop part of `require_plan_approval`) and the record of the user's last message therefore do not run there.

`RUNTIME_HOOK_NARROWINGS` has no entry for Antigravity, so `along doctor` does not mention it. Whether Antigravity offers matching events was not checked.

## Requirements
- REQ-1: This issue MUST record whether Antigravity supports end-of-turn and prompt-submit hook events, with the source.
- REQ-2: The Antigravity manifest MUST register `Stop` and `UserPromptSubmit` when the runtime supports them.
- REQ-3: `README.md`, the capability matrix and `RUNTIME_HOOK_NARROWINGS` MUST name the missing events when the runtime does not support them.

## Acceptance Criteria
- [ ] The answer about Antigravity events is recorded here.
- [ ] `along doctor` and the documentation agree with the installed manifest.
- [ ] Automated tests passing
