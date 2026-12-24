---
protocol: along
protocol_version: "4.9.1"
slug: doctor-hangs-on-submodules
type: bug
status: done
completed: 2026-12-19
priority: medium
created: 2026-12-16
updated: 2026-12-19
agent: claude-code
tags: [doctor, submodules, timeouts]
blocked_by: [debt--unified-repo-config-yaml]
related: [debt--external-runtime-inspection-gaps]
plan_status: approved
---

# along doctor hangs in monorepo with submodules; git subcommands lack timeouts

## Problem
`along doctor` run from the monorepo root with submodules hung twice in one session and did not finish. Likely cause: git subcommands run inside submodules that fail with "detected dubious ownership" and have no timeout.

## Requirements
- REQ-1: Each git subprocess in doctor MUST run with a short timeout (3-5 s) and MUST report failure as a diagnostic.
- REQ-2: doctor MUST finish in bounded time when a submodule is unreadable.

## Acceptance Criteria
- [x] Test: a submodule with dubious ownership is reported, and doctor exits
- [x] Automated tests passing
- [x] Automated tests passing
