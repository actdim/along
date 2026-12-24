---
protocol: along
protocol_version: "4.9.1"
slug: codex-hooks-not-enforced
type: bug
status: done
completed: 2026-12-16
priority: high
created: 2026-12-12
updated: 2026-12-16
agent: claude-code
tags: [hooks, codex, risk]
blocked_by: [bug--init-relative-hook-command]
related: [spike--acp-runtime-hook-parity]
plan_status: approved
---

# Along gates are not enforced in Codex: hooks.json entries are ignored

## Problem
Observed 2026-12-12 on Windows with codex-cli 0.172.0 (`codex features list`: `hooks stable true`) and the global
`~/.codex/hooks.json` written by `install.ps1 -Target all`:

- `codex exec -s workspace-write` in an Along-initialised probe repo appended a line to `.along/ISSUES.md` with
  `apply_patch`. `[gate: projection-protection]` did not deny it and no event reached the hook ledger
  (`.along/.session/*/events.jsonl`).
- The same through `@agentclientprotocol/codex-acp` 2.14.0: `create` and `deny` scenarios ran, no ledger events,
  projection changed. Antigravity and OpenCode in the same repo recorded `edit` and `deny` events.

So no Along gate is enforced for Codex sessions, natively or over ACP.

Likely cause: `alongkit.hooks.config.get_codex_hook_manifest` writes flat entries
(`{"matcher": ..., "command": ...}` under `PreToolUse` / `PostToolUse` / `Stop`). The same file also holds a
nested `UserPromptSubmit` entry (`{"hooks": [{"type": "command", ...}]}`) that calls
`along_hook.py --runtime claude`, so the file mixes two formats and one entry names the wrong runtime.
To be confirmed against the Codex hooks schema of the installed version.

## Requirements
- REQ-1: `along hook install --runtime codex` MUST write `hooks.json` in the format the supported Codex versions
  load, and a Codex session MUST record ledger events and honour PreToolUse denials.
- REQ-2: Every Along entry in `hooks.json` MUST call `along_hook.py --runtime codex`.
- REQ-3: `along doctor` MUST report Codex hook entries in a format Codex ignores.

## Acceptance Criteria
- [x] `codex exec` edit of `.along/ISSUES.md` in a probe repo is denied by `[gate: projection-protection]`.
- [x] `tests/conformance/acp_probe.py run --runtime codex --scenario deny` shows a `deny` event and an unchanged projection.
- [x] Regression test for the manifest format; affected tests pass.
