---
protocol: along
protocol_version: "4.9.1"
slug: kb-sync-strict-fresh-clone
type: docs
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [docs, ci, links]
blocked_by: []
related: []
---

# Documented CI sequence fails on a fresh clone

## Problem
Section 5 of `docs/topic--cli-reference.md` recommends `along kb-sync --strict --strict-sections` for CI. On a fresh clone of this repository it exits 1: 29 links lead into `node_modules`, mostly from the dependency topics. `docs/topic--setup-and-workflow.md` already calls the link check report-only until those links are fixed, but no issue tracks the fix and the CI example does not mention it.

## Requirements
- REQ-1: `along kb-sync --strict` MUST exit 0 on a fresh clone of this repository without installed packages.

## Acceptance Criteria
- [ ] The sequence in `docs/topic--cli-reference.md` passes its `kb-sync` step on a fresh clone.
- [ ] The report-only note in `docs/topic--setup-and-workflow.md` is removed or updated.
- [ ] Automated tests passing
