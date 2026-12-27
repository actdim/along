---
protocol: along
protocol_version: "4.9.1"
slug: hooks-fail-open-in-subfolders
type: bug
status: done
completed: 2026-12-27
priority: critical
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [hooks, gates, linux, windows, security]
blocked_by: []
related: []
plan_status: approved
---

# Runtime hooks fail open when the session's working directory is a subfolder

## Problem
With the default install and a system Python that has no `ruamel.yaml` (the usual case on Linux with `uv`), every runtime gate is off as soon as the payload `cwd` is a subfolder of the repository, even with `CLAUDE_PROJECT_DIR` pointing at the root.

Reproduction (5.0.0): install with `install.sh --target=all`, then feed `along_hook.py --runtime claude --event PreToolUse` a `Write` to `.along/ISSUES.md`. With `cwd` at the root it is denied (exit 2). With `cwd` in `tests/` it is allowed (exit 0) and stderr shows `Internal error (fail-open): missing required package ruamel.yaml`. A source edit without an issue, a `Read` of `~/.ssh/id_rsa` and a `Stop` with open work pass the same way. Seen with the Claude Code and Codex adapters. `along doctor`, run in the same subfolder, still reports `Gate enforcement: mechanical`.

Side effect: in a repository without Along the same error is printed on every hooked tool call.

Cause: `hookpreflight.preflight` runs before `bootstrap.ensure_deps` and calls `repo.find_hook_root`. For a folder without its own `.along/`, `repo.declared_root` reads `context_roots` through `hostconfig.load_host_config()`, which needs `ruamel.yaml`. `repo.configured_context_roots` (`scripts/alongkit/repo.py:127-131`) catches `HostConfigError`, `OSError` and `ValueError`, but `bootstrap.MissingDependency` is a `RuntimeError`, so it reaches the fail-open handler in `along_hook.py` before the re-exec into `~/.along/venv`. The YAML read came with 387b0250. Without `~/.along/config.yaml`, or when the hook runs under an interpreter that has the package, the gates work.

Windows is affected too (checked 2026-12-27 against the installed 5.0.0 engine): the registered command is `python .../along_hook.py`, and that Python has no `ruamel.yaml`. The trigger is the session's `cwd`, not the folder of the edited file. Local transcripts of this repository show the error in 9 sessions from 2026-12-17 to 2026-12-25 (56 `PreToolUse` and 2 `Stop` calls passed unchecked). Whether any of those calls should have been denied was not checked.

## Requirements
- REQ-1: `along_hook.py` MUST return the same decision for a payload whose `cwd` is a subfolder as for one whose `cwd` is the repository root, when the interpreter lacks `ruamel.yaml`.
- REQ-2: `along_hook.py` MUST write nothing to stderr when no Along context applies and the interpreter lacks `ruamel.yaml`.
- REQ-3: `along doctor` MUST report a failure when a probe hook call from a subfolder does not reach the gate pipeline.

## Acceptance Criteria
- [x] A test runs the hook under an interpreter without `ruamel.yaml`, with the default host config and `cwd` in a subfolder, and gets a denial for a projection write.
- [x] The same test covers `Stop` and a credential-store read.
- [x] A hook call outside any Along context exits 0 with empty stderr.
- [x] Automated tests passing
