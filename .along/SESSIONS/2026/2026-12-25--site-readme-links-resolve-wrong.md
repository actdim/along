---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: site-readme-links-resolve-wrong
agent: claude-code
branch: main
commit: a5afb9fd
summary: 'README links resolve against the repository root on the docs site: a link to a repository file becomes its GitHub blob URL instead of a missing page under docs/, docs/ links, LICENSE and images keep their site paths, and mkdocs build --strict passes.'
issues_advanced: []
issues_completed: [bug--site-readme-links-resolve-wrong]
decisions: []
files: [hooks/rewrite_links.py, tests/test_mkdocs_link_hook.py]
---

# Session: Site readme links resolve wrong

## Summary
README links resolve against the repository root on the docs site: a link to a repository file becomes its GitHub blob URL instead of a missing page under docs/, docs/ links, LICENSE and images keep their site paths, and mkdocs build --strict passes.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: site-readme-links-resolve-wrong
- 2026-12-25T17:04:09Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T17:05:00Z edit hooks/rewrite_links.py (x4)
- 2026-12-25T17:05:06Z edit tests/test_mkdocs_link_hook.py (x2)
- 2026-12-25T17:14:05Z test pass (Pre-Commit Quality Gate)
