---
protocol: along
protocol_version: "4.9.1"
slug: changelog-backfill-v5-0
type: docs
status: open
priority: medium
created: 2026-12-19
updated: 2026-12-19
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# Backfill CHANGELOG Unreleased and topic docs for week's closed fixes

## Problem
`CHANGELOG.md` section "Unreleased" lists four items (inference, multi-root containment, unified repo config, host and runtime config). The fixes closed between 2026-12-12 and 2026-12-19 are recorded only in `.along/HISTORY.md`. Examples: `stop-hook-denial-loop`, `codex-hooks-not-enforced`, `containment-grep-regex-as-path`, `doctor-hangs-on-submodules`, `plan-approval-denial-storm`, `along-command-permission-allowlist`, `history-typed-entries`. `docs/` has no topic coverage for the permission allowlist or the plan-approval hint.

## Requirements
- REQ-1: `CHANGELOG.md` "Unreleased" MUST contain one entry for every feat or bug closed between 2026-12-12 and 2026-12-19, generated from `HISTORY.md` or the commit list.
- REQ-2: `docs/topic--runtime-hooks-and-gates.md` MUST describe the Stop-loop break, the plan-approval next-step hint, and the `along permissions` allowlist.
- REQ-3: Every `docs/topic--*.md` file changed MUST pass `along kb sync --check`.

## Acceptance Criteria
- [ ] CHANGELOG "Unreleased" has an entry for each week's closed feat and bug.
- [ ] Runtime hooks topic documents the three behaviours in REQ-2.
- [ ] `along kb sync --check` passes.
- [ ] Automated tests passing.
