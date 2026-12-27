---
protocol: along
protocol_version: "4.9.1"
slug: run-proxy-ignores-cwd
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [cli, run]
blocked_by: []
related: []
---

# along run executes the command in the repository root

## Problem
`along run <cmd>` changes to the repository root before it starts the command. From `docs/`, `along run pwd` prints the root and `along run ls INDEX.md` fails with `No such file or directory`. A command with relative paths can act on other files than the user meant.

Cause: `proc.run_passthrough(exec_args, cwd=repo_root)` in `scripts/along_hook.py:299`.

## Requirements
- REQ-1: `along run <cmd>` MUST execute the command in the caller's current directory.
- REQ-2: `along run <cmd>` MUST pass the caller's current directory to the gate event as `Cwd`.

## Acceptance Criteria
- [ ] `along run pwd` from a subfolder prints that subfolder (test).
- [ ] Automated tests passing
