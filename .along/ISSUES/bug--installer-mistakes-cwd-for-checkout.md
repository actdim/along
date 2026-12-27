---
protocol: along
protocol_version: "4.9.1"
slug: installer-mistakes-cwd-for-checkout
type: bug
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [installer]
blocked_by: []
related: []
---

# One-line installer takes the current folder for an Along checkout

## Problem
With `curl ... | bash` the script has no path of its own, `dirname "$0"` is `.`, and `SCRIPT_DIR` becomes the current directory (`install.sh:114`). If that directory has `skills/` and `scripts/`, the bootstrap is skipped.

In such a project the run copies the project's skills into the provider home, reports missing `configure_mcp.py` and `install_manifest.py`, and ends with `Done.` and exit code 0. Along is not installed.

## Requirements
- REQ-1: `install.sh` MUST accept a directory as an Along checkout only when it contains `scripts/alongkit` and `scripts/install_manifest.py`.
- REQ-2: `install.sh` MUST bootstrap from the remote repository when it is read from standard input.

## Acceptance Criteria
- [ ] Piping `install.sh` into bash inside a project with `skills/` and `scripts/` bootstraps Along and copies no project file (test).
- [ ] Automated tests passing
