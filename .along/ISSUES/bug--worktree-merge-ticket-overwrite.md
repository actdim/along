---
protocol: along
protocol_version: "4.9.1"
slug: worktree-merge-ticket-overwrite
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [worktree, lifecycle]
blocked_by: []
related: []
---

# Worktree merge fails on the ticket edited by along start

## Problem
`along start <slug> --worktree` sets `status: in-progress` in the primary checkout and copies the ticket into the worktree, telling the agent to commit it with the work. After that commit `along worktree merge <slug>` stops: `Your local changes to the following files would be overwritten by merge: .along/ISSUES/<key>.md`.

The local change is the edit that `along start` itself left uncommitted in the primary checkout. Reverting it by hand lets the merge pass.

Reproduction (5.0.0): commit the ticket, `along start <slug> --worktree`, change its body in the worktree or keep the copied edit, commit it there, `along worktree merge <slug>` from the primary checkout.

## Requirements
- REQ-1: `along worktree merge` MUST succeed when the only uncommitted change of the ticket in the primary checkout is the one `along start` made.
- REQ-2: `along worktree merge` MUST keep a ticket change made by the user in the primary checkout and report it when it conflicts with the worktree branch.

## Acceptance Criteria
- [ ] start with `--worktree`, commit of the ticket in the worktree and merge pass without manual steps (test).
- [ ] A user edit of the ticket in the primary checkout is not lost (test).
- [ ] Automated tests passing
