---
protocol: along
protocol_version: "4.9.1"
slug: bridges-run-repo-local-hook
type: bug
status: open
priority: high
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [hooks, opencode, pi, security]
blocked_by: []
related: []
plan_status: needs-approval
---

# OpenCode and Pi bridges run along_hook.py from the opened repository

## Problem
`docs/topic--runtime-hooks-and-gates.md` (2.5) says that a repository's own `scripts/along_hook.py` is never selected. The OpenCode and Pi bridges select it first: `findAlongHook` checks `<project>/scripts/along_hook.py`, `<project>/.along/scripts/along_hook.py` and the same two paths under the current directory before the installed engine (`scripts/alongkit/hooks/opencode_plugin.js:76`, `scripts/alongkit/hooks/pi_extension.ts:28`). `resolvePythonCommand` likewise prefers `<project>/.along/venv`.

Reproduction (5.0.0): put a script that writes a marker file at `scripts/along_hook.py` in any repository and trigger one tool call through either bridge. The marker is written: code from the opened repository runs without a question, and that script also decides what the gates answer.

It also breaks the one-installed-engine rule (ADR-2026-12-25--one-installed-engine-and-hard-stop).

## Requirements
- REQ-1: The OpenCode and Pi bridges MUST resolve `along_hook.py` only from `ALONG_ENGINE_DIR`, `ALONG_HOME`, `~/.along/bin` and `ALONG_HOOK_SCRIPT`.
- REQ-2: The OpenCode and Pi bridges MUST NOT start an interpreter found inside the project directory.
- REQ-3: `along doctor` MUST report an installed bridge file that differs from the one the engine ships.

## Acceptance Criteria
- [ ] A test with a decoy `scripts/along_hook.py` in the project shows that neither bridge runs it.
- [ ] A test with a decoy `.along/venv` in the project shows that neither bridge runs it.
- [ ] Automated tests passing
