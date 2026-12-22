---
protocol: along
slug: deterministic-entity-cli-and-powershell-escaping-resilience
type: feat
status: done
completed: 2026-08-31
priority: high
created: 2026-08-31
updated: 2026-08-31
agent: antigravity
tags: [cli, scripts, resilience, powershell]
milestone: v2.1.0-along
blocked_by: []
related: []
---

# Deterministic Entity CLI and PowerShell Escaping Resilience

Agents created and edited entities through inline PowerShell/Python snippets that broke on shell escaping. 48eb750d added native entity and scratchpad subcommands to `scripts/along_exec.py` so these operations go through the CLI instead.

## Acceptance Criteria
- [x] `along_exec.py` exposes native entity and scratchpad subcommands (evidence: scripts/along_exec.py command table `issue`, `milestone`, `decision`, `scratch` handlers; added in 48eb750d)
- [x] Entity management through the CLI is covered by tests (evidence: tests/test_skills_and_scripts.py::test_12_along_exec_entity_management, tests/test_session_blackboard.py::test_scratch_cli_lifecycle)
- [x] Automated tests passing (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed)
