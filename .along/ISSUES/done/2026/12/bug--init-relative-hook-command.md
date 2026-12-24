---
protocol: along
protocol_version: "4.9.1"
slug: init-relative-hook-command
type: bug
status: done
completed: 2026-12-16
priority: high
created: 2026-12-12
updated: 2026-12-16
agent: claude-code
tags: [hooks, init]
blocked_by: []
related: [spike--acp-runtime-hook-parity]
plan_status: approved
---

# along init writes repo-relative hook command that breaks consumer repos

## Problem
`along init` runs `along hook install --runtime all` for the target repository. For a non-global install
`alongkit.hooks.config.get_hook_command` always returns `python scripts/along_hook.py --runtime <rt> --event <ev>`,
a path that exists only in the Along source repository. Any other repository initialised this way gets a
`.claude/settings.json` (and the other runtimes' configs) whose hooks cannot start.

Observed 2026-12-12 in a fresh probe repository (`git init`, `along init --profile standard`) driven by
`claude-agent-acp` 0.117.1: the project `UserPromptSubmit` hook failed with
`can't open file '<repo>\scripts\along_hook.py'`, exit 2, and Claude Code blocked the prompt ("UserPromptSubmit
operation blocked by hook"). The same happens in the Claude Code CLI, independent of ACP. The global hooks in
`~/.claude/settings.json` (absolute `~/.along/bin/along_hook.py`) are fine; the project hooks are an extra,
broken copy. `hooks/config.py` already purges workaround `scripts/along_hook.py` files in consumer repos
(`is_dev_repo`), so the relative command only works in the dev repo.

## Requirements
- REQ-1: A local hook install in a repository that is not the Along dev repo MUST write a command that starts
  (absolute installed `along_hook.py`, or no project hooks when global hooks are installed), for every runtime.
- REQ-2: `along doctor` MUST report project hook commands whose script path does not exist.
- REQ-3: A test MUST run `along init` on a fixture repo (not the dev repo) and check every written hook command
  points to an existing script.

## Acceptance Criteria
- [x] Fresh `along init` in a non-dev repo leaves no hook command pointing to `scripts/along_hook.py`.
- [x] `along doctor` flags a broken project hook command.
- [x] Regression test for REQ-3 passes; `python .along/scripts/test.py -q` passes.
