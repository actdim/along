---
protocol: along
protocol_version: "4.9.1"
slug: done-issue-acceptance-criteria-backfill
type: debt
status: done
completed: 2026-12-22
priority: low
created: 2026-12-19
updated: 2026-12-22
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

## Result (2026-12-22)
- Before: `along doctor` 141 warnings, of them `stub-issues` 113 done issues (51 without an AC section, 13 with template text, 49 with 192 unchecked items). After: 0 stub issues; doctor 0 errors, 27 warnings (none issue-hygiene).
- 51 legacy records got an AC note citing the delivering commit. All 13 template issues proved real (commits found) and got concrete, evidenced criteria; none was a stub, so none was cancelled.
- About 250 items ticked, each with a test, file or commit reference. Items without evidence were not ticked: superseded ones say what replaced them, and missing work went to new issues: `bug--subprocess-text-without-encoding-regression`, `debt--session-create-flag-standardization`, `task--opencode-live-run-verification`, `debt--skill-docs-engine-path-fallbacks`, `debt--session-start-token-target`, `feat--hook-transcript-stream`, `debt--backfill-test-gaps` (Aspire check already lives in `feat--otlp-grpc-transport`).

## Acceptance Criteria
- [x] No `done/` issue has the template placeholder text. (evidence: `validate_issue_completion` over all 113 flagged files: 0 failing)
- [x] `along doctor` issue-hygiene warnings are 0. (evidence: `along doctor` 2026-12-22: no `stub-issues` block, 0 errors)
- [x] Unverified items are either checked with evidence or reopened as their own issue. (evidence: the seven new issues listed above)
- [x] Automated tests passing. (evidence: `python .along/scripts/test.py -q` 2026-12-22 after the last edit: 2842 passed, 0 failed)
