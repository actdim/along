---
protocol: along
protocol_version: "4.9.1"
slug: skill-install-profiles
type: feat
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [skills, install, context-budget]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: [feat--skill-trigger-eval-set]
---

# Skill install profiles (core, full) with a startup context budget

The installer (`install.ps1`, `install.sh`, `scripts/alongkit/install.py`) puts all 22 skills
into every runtime. Each installed skill's description is loaded into the agent's context at
session start, whether the project uses the dashboard, the daemon, WebDev or the graph
tools or not. `along context-budget` (`scripts/alongkit/budget.py`) already measures per-skill
footprints, but nothing acts on the number.

Idea taken from agent-harness-next (skill profiles with a startup context budget): install a
named set of skills, and fail or warn when the startup footprint exceeds a budget.

## Requirements
- REQ-1: Along MUST define named skill profiles, at least `core` (commit, test, build, wrap, kb-search, issue and decision sync) and `full` (all skills), in one tracked manifest.
- REQ-2: The installers MUST accept a profile (`-Profile core` / `--profile core`) and record it in `~/.along/install-manifest.json`; `full` stays the default until a release note says otherwise.
- REQ-3: A repository MUST be able to request extra skills in `.along/config.yaml`, and `along doctor` MUST report requested skills that are not installed.
- REQ-4: `along context-budget` MUST report the startup footprint of the installed profile against a configurable budget and warn when it is exceeded.
- REQ-5: Uninstall and update MUST respect the recorded profile.

## Acceptance Criteria
- [ ] `core` and `full` install, update and uninstall cleanly on Windows and Unix installers; covered by installer tests.
- [ ] Context budget shows the per-profile startup footprint.
- [ ] Install docs updated.
- [ ] Automated tests passing.
