---
protocol: along
protocol_version: "4.9.1"
slug: uninstall-leaves-runtime-hooks
type: bug
status: done
completed: 2026-12-29
priority: high
created: 2026-12-27
updated: 2026-12-29
agent: unknown
tags: [installer, hooks]
blocked_by: []
related: []
plan_status: approved
---

# Uninstall leaves runtime hooks that point at a deleted engine

## Problem
`install.sh --uninstall` removes the files of the manifest and leaves the hook entries in `~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.gemini/config/hooks.json` and `~/.dsh`, plus the OpenCode plugin and the Pi extension.

The entries run `python3 ~/.along/bin/along_hook.py`, which no longer exists, and Python exits 2. `docs/topic--runtime-hooks-and-gates.md` (4, item 5) states that Claude Code reads this exit code as a block on every tool. No command removes the entries: `along hook install --uninstall` works only with `--git`. The effect was checked by exit code, not in a live Claude Code session.

Cause: `install.uninstall` (`scripts/alongkit/install.py:856`) works from the manifest file list, and edits of provider settings are not recorded there.

Reproduced on Windows with `install.sh` in a throwaway home (2026-12-27): 638 of 638 recorded files removed, all hook entries left, the leftover command exits 2. `install.ps1 -Uninstall` calls the same `install_manifest.py uninstall`; it was read, not run.

## Requirements
- REQ-1: `install.sh --uninstall` and `install.ps1 -Uninstall` MUST remove every Along hook entry that the install registered from provider configuration files.
- REQ-2: The uninstall MUST delete the OpenCode plugin and the Pi extension when their content is the one Along wrote.
- REQ-3: The uninstall MUST NOT change hook entries or settings that Along did not write.

## Acceptance Criteria
- [x] Install then uninstall leaves no `along_hook.py` reference in any provider home (test).
- [x] A foreign `Stop` hook present before the install is still there after the uninstall (test).
- [x] Automated tests passing
