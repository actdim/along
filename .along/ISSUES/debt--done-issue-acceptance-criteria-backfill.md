---
protocol: along
protocol_version: "4.9.1"
slug: done-issue-acceptance-criteria-backfill
type: debt
status: open
priority: low
created: 2026-12-19
updated: 2026-12-19
agent: claude-code
tags: []
blocked_by: []
related: []
plan_status: approved
---

# Backfill mandatory Acceptance Criteria in legacy done issues (doctor: 138 warnings)

## Problem
`along doctor` reports 138 warnings and 0 errors. Most come from legacy issues in `.along/ISSUES/done/` that have no `## Acceptance Criteria` section, placeholder text, or unchecked boxes. Some are template stubs, such as `docs--ground-topic-based-docs`. Completed work cannot be verified against its criteria. Unchecked items sit in `feat--agent-run-protocol-core`, including the OpenObserve and Aspire end-to-end check.

## Requirements
- REQ-1: Every issue in `done/` MUST either have a valid Acceptance Criteria section with checked items, or be annotated as a legacy record with the reason.
- REQ-2: Template-only stubs MUST be cancelled through `along issue done --status cancelled`, not deleted.
- REQ-3: `along doctor` MUST report 0 issue-hygiene warnings after the backfill.

## Acceptance Criteria
- [ ] No `done/` issue has the template placeholder text.
- [ ] `along doctor` issue-hygiene warnings are 0.
- [ ] Unverified items are either checked with evidence or reopened as their own issue.
- [ ] Automated tests passing.
