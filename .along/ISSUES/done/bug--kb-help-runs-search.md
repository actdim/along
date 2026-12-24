---
protocol: along
protocol_version: "4.9.1"
slug: kb-help-runs-search
type: bug
status: done
completed: 2026-12-23
priority: low
created: 2026-12-22
updated: 2026-12-23
agent: claude-code
tags: [kb]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: [debt--skill-docs-engine-path-fallbacks]
plan_status: approved
---

# along kb --help runs a search instead of printing help

## Problem
`scripts/along_exec.py` routes `along kb <sub>`: `sync` goes to `along_kb_sync.py`, anything else to `along_kb_search.py` with `extra_args[1:]`. For `along kb --help` the sub is `--help`, which is dropped, so the engine runs a search for an empty query ("=== Along Unified Knowledge Search: '' (0 matches) ===") and exits 0. Found by `debt--skill-docs-engine-path-fallbacks` (the skill-command help test, `tests/test_skill_commands.py`, lists `kb` as a known help bug under this key).

## Requirements
- REQ-1: `along kb --help` / `-h` MUST print usage for the `kb` group (`sync`, `search`) and exit 0 without running a search.

## Acceptance Criteria
- [x] `along kb --help` prints a usage line and runs no search.
- [x] `kb` removed from `KNOWN_HELP_BUGS` in `tests/test_skill_commands.py`.
- [x] Automated tests passing
