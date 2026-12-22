---
protocol: along
protocol_version: "4.4.4"
slug: windows-hook-fail-open
type: bug
status: done
completed: 2026-10-05
priority: high
created: 2026-10-04
updated: 2026-10-05
agent: claude-code
tags: [hooks, windows]
blocked_by: []
related: []
---

# Global hook path breaks under Git Bash on Windows; missing ruamel.yaml blocks every tool

Global hook commands on Windows carried backslash paths that Git Bash mangled, and `along_hook.py` exited 2 when `ruamel.yaml` was missing, which blocked every tool call. Fixed in 59c0c51c: hook paths use forward slashes and the hook fails open (exit 0) on a missing dependency.

## Acceptance Criteria
- [x] Global hook commands on Windows use forward slashes (evidence: tests/test_update_and_hooks_hardening.py::test_global_hook_command_has_no_backslashes, ::test_format_hook_script_path_windows_forward_slashes)
- [x] `along_hook.py` fails open when dependencies are missing (evidence: scripts/along_hook.py line 36; tests/test_update_and_hooks_hardening.py::test_along_hook_fails_open_without_deps)
- [x] Automated tests passing (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed)
