---
protocol: along
protocol_version: "4.9.1"
slug: decision-conflict-false-positive
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [decisions, doctor]
blocked_by: []
related: []
---

# Decision conflict check fails on a mere mention of another ADR

## Problem
On a clean checkout of 5.0.0 `along doctor --entities` and `along decision sync --check` exit 1: `Active ADR 'gates-never-read-command-text' references 'docker-isolation-now-gvisor-later'`. The newer ADR names the older one as a mechanism that stays in force and supersedes a different ADR. The full `along doctor` run does not show the error.

Cause: `check_decision_conflicts` (`scripts/alongkit/entities/decisions.py:445`) treats any "supersede" or "replace" word on the same line as the mention as a replacement. The ADR decision is one long line that ends with `Supersedes ADR-2026-10-17--gates-judge-results-not-commands`.

## Requirements
- REQ-1: `check_decision_conflicts` MUST NOT report a conflict when the superseding statement names another ADR.
- REQ-2: `along doctor` MUST show entity errors that `along doctor --entities` reports, or name that command.

## Acceptance Criteria
- [ ] `along doctor --entities` exits 0 on the current ADR set.
- [ ] A test covers a one-line decision that mentions one ADR and supersedes another.
- [ ] A real unrecorded replacement is still reported (test).
- [ ] Automated tests passing
