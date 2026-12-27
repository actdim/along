---
protocol: along
protocol_version: "4.9.1"
slug: stop-hook-repeated-entity-scans
type: debt
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [hooks, performance]
blocked_by: []
related: []
---

# Stop hook parses the whole entity archive several times per call

## Problem
In this repository (about 1100 entities) one `Stop` call takes about 5.6 seconds on a 4-core Linux machine when an entity file changed, and about 2 seconds when none did. The OpenCode and Pi bridges stop waiting after 10 seconds, so a slower machine can hit the limit.

A profile of one call shows 3092 front-matter parses, which take nearly all of the time, and five runs of `entities.archive.scan`. `entity_reference_integrity`, `wrapped_work_uncommitted` and `projection_sync_before_stop` each read the archive on their own.

## Requirements
- REQ-1: The Stop pipeline MUST parse each entity file at most once per hook call.
- REQ-2: The Stop pipeline MUST read closed issues from the index cache when the cached entry matches the file.

## Acceptance Criteria
- [ ] A test counts front-matter parses during one `Stop` on a fixture with archived issues and finds no file parsed twice.
- [ ] The time of one `Stop` in this repository before and after the change is recorded in this issue.
- [ ] Automated tests passing
