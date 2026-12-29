---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-29
slug: worktree-links-not-ignored-posix
agent: unknown
branch: claude/project-thread-olyfgc
commit: a34dcf9
summary: 'Dependency links that Along makes in a worktree are ignored on Linux and macOS as well: the exclude patterns are written without a trailing slash, and links Along created itself no longer count as uncommitted work, so wrap and worktree close pass without force. A worktree whose git status cannot be read is now a blocker instead of clean.'
issues_advanced: []
issues_completed: [bug--worktree-links-not-ignored-posix]
decisions: []
---

# Session: Worktree links not ignored posix

## Summary
Dependency links that Along makes in a worktree are ignored on Linux and macOS as well: the exclude patterns are written without a trailing slash, and links Along created itself no longer count as uncommitted work, so wrap and worktree close pass without force. A worktree whose git status cannot be read is now a blocker instead of clean.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: worktree-links-not-ignored-posix
- 2026-12-29T18:32:22Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-29T18:32:30Z plan recorded: revision 2 (along plan revise): An unreadable worktree must not be removed as clean
