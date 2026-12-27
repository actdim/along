---
protocol: along
protocol_version: "4.9.1"
slug: dep-scan-erases-dependency-docs
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [dep-scan, docs]
blocked_by: []
related: []
---

# along dep-scan erases dependency topics when node_modules is absent

## Problem
On a fresh clone without installed packages `along dep-scan` replaces the tables in `docs/topic--dependencies.md` and `packages/dashboard-ui/docs/topic--dependencies.md` with `No active external dependencies with AI instructions were detected.` It also resets `created` and changes `slug: dependencies` to `slug: topic--dependencies`.

`along dep-scan --json` rewrites the same files, while the CLI reference describes it as emitting raw JSON.

Cause: `run_scanner` in `scripts/along_dep_scan.py` writes the topics before `--json` is looked at (`main`, line 1385), and only `--check` turns the writes off.

## Requirements
- REQ-1: `along dep-scan` MUST keep the existing dependency tables and print a warning when declared packages are not installed.
- REQ-2: `along dep-scan --json` MUST NOT write files.
- REQ-3: `along dep-scan` MUST keep `slug` and `created` of an existing topic.

## Acceptance Criteria
- [ ] `along dep-scan` on a clone without `node_modules` leaves both topics unchanged (test).
- [ ] `along dep-scan --json` leaves the working tree unchanged (test).
- [ ] Automated tests passing
