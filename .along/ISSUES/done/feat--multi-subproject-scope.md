---
protocol: along
protocol_version: "4.9.1"
slug: multi-subproject-scope
type: feat
status: done
completed: 2026-12-21
priority: medium
created: 2026-12-16
updated: 2026-12-21
agent: claude-code
tags: [sessions, subprojects, scope]
blocked_by: []
related: []
plan_status: approved
---

# Allow one session to bind scope across parent issue and nested subproject without gate churn

## Problem
A session holds one active issue binding. Working on a parent task in src/app-core while editing a linked file in the nested templates/app triggers require_active_issue (d-5e110c). Using `--write-scope` gets reset or conflicts with subproject boundaries when `along start` switches issues.

## Requirements
- REQ-1: A session MUST be able to declare a write scope covering a parent issue and a nested subproject issue.
- REQ-2: Switching the active issue MUST NOT reset an existing write scope.

## Acceptance Criteria
- [x] Test: parent and nested-subproject edits pass without a gate denial in one session
- [x] Test: switching the active issue keeps the write scope
- [x] Automated tests passing
- [x] Automated tests passing
