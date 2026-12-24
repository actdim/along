---
protocol: along
protocol_version: "4.4.4"
slug: cached-runtime-venv
type: debt
status: done
completed: 2026-10-05
priority: high
created: 2026-10-04
updated: 2026-10-05
agent: claude-code
tags: [hooks, bootstrap, performance]
blocked_by: []
related: []
---

# Hooks re-resolve ruamel.yaml via uv run on every call; use a cached ~/.along/venv

Each hook call re-resolved `ruamel.yaml` through `uv run`, adding latency to every tool call. Since 59c0c51c `ensure_deps` re-executes into a cached `~/.along/venv` (override `ALONG_VENV`) that is built once with uv and rebuilt when its dependency stamp is stale.

## Acceptance Criteria
- [x] `ensure_deps` reuses a cached `~/.along/venv` (evidence: scripts/alongkit/bootstrap.py::runtime_venv_dir; tests/test_update_and_hooks_hardening.py::test_ensure_deps_reuses_cached_venv)
- [x] The venv is built once and rebuilt on a stale stamp, with no partial env on failure (evidence: tests/test_update_and_hooks_hardening.py::test_ensure_deps_builds_venv_then_reexecs_into_it, ::test_ensure_deps_rebuilds_venv_with_stale_stamp, ::test_build_venv_failure_leaves_no_partial_env)
- [x] Automated tests passing (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed)
