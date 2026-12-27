---
protocol: along
protocol_version: "4.9.1"
slug: commit-binding-unknown-issue
type: debt
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [gates, git]
blocked_by: []
related: []
---

# Commit binding accepts an issue key that does not exist

## Problem
With the git hooks installed, `docs: note (refs #no-such-issue-here)` passes the `commit-msg` hook. `commit_issue_binding` checks the form of the reference only (`scripts/alongkit/hooks/default_gates.yaml`). `AGENTS.md` says that every commit names the active issue, so a typo in a slug leaves a commit that belongs to no issue. `along history-sync --gaps` finds it only afterwards.

## Requirements
- REQ-1: The `commit-msg` hook MUST report a referenced slug that matches no open or archived issue of the repository.
- REQ-2: `docs/topic--declarative-gates-and-traceability.md` MUST state whether an unknown slug is refused or only reported.

## Acceptance Criteria
- [ ] A commit message with an unknown slug gets the documented result (test).
- [ ] A message naming an archived issue passes (test).
- [ ] Automated tests passing
