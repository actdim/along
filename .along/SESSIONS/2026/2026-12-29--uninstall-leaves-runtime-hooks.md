---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-29
slug: uninstall-leaves-runtime-hooks
agent: unknown
branch: claude/project-thread-olyfgc
commit: 3a33236
summary: Uninstall takes Along's runtime hooks out of the Claude, Codex, Antigravity, Cursor and DSH settings and removes the OpenCode plugin and the Pi extension before it deletes the engine. Foreign hooks and settings stay. A settings file that cannot be parsed or written stops the uninstall before any installed file is deleted.
issues_advanced: []
issues_completed: [bug--uninstall-leaves-runtime-hooks]
decisions: []
---

# Session: Uninstall leaves runtime hooks

## Summary
Uninstall takes Along's runtime hooks out of the Claude, Codex, Antigravity, Cursor and DSH settings and removes the OpenCode plugin and the Pi extension before it deletes the engine. Foreign hooks and settings stay. A settings file that cannot be parsed or written stops the uninstall before any installed file is deleted.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: uninstall-leaves-runtime-hooks
- 2026-12-29T18:38:54Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-29T18:39:28Z plan recorded: revision 2 (along plan revise): Cases found while writing the tests

## Blackboard Record (2, 2026-12-29T20:42:40Z)

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 2 revision(s)).

### Execution Trace

#### Execution Trace: uninstall-leaves-runtime-hooks
- 2026-12-29T20:26:54Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-29T20:28:31Z plan recorded: revision 3 (along plan revise): Windows CI: hooks registered under the 8.3 name of the script were not recognised
