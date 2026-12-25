---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-25
slug: readme-branding-and-diagrams
agent: claude-code
branch: main
commit: 12027dc2
summary: Along has an emblem (D1), a dark and light banner, a social preview and three how-it-works diagrams (structure, human process, daemon preview) as static SVGs under docs/assets/; README opens with them, the docs site shows the emblem as logo and favicon with a brand palette, the link hook resolves src/srcset of inline images, and the dashboard favicon is the emblem.
issues_advanced: []
issues_completed: [docs--readme-branding-and-diagrams]
decisions: []
files: [.along/ISSUES/bug--site-readme-links-resolve-wrong.md, .along/ISSUES/docs--readme-branding-and-diagrams/drafts/generate_assets.py, README.md, docs/assets/brand/extra.css, docs/topic--setup-and-workflow.md, hooks/rewrite_links.py, mkdocs.yml, packages/dashboard-ui/index.html, tests/test_mkdocs_link_hook.py]
---

# Session: Readme branding and diagrams

## Summary
Along has an emblem (D1), a dark and light banner, a social preview and three how-it-works diagrams (structure, human process, daemon preview) as static SVGs under docs/assets/; README opens with them, the docs site shows the emblem as logo and favicon with a brand palette, the link hook resolves src/srcset of inline images, and the dashboard favicon is the emblem.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: readme-branding-and-diagrams
- 2026-12-25T16:21:13Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-25T16:28:47Z edit .along/ISSUES/docs--readme-branding-and-diagrams/drafts/generate_assets.py (x3)
- 2026-12-25T16:29:20Z edit hooks/rewrite_links.py
- 2026-12-25T16:29:23Z edit tests/test_mkdocs_link_hook.py
- 2026-12-25T16:29:52Z edit README.md (x2)
- 2026-12-25T16:30:24Z edit mkdocs.yml (x2)
- 2026-12-25T16:30:27Z edit docs/assets/brand/extra.css
- 2026-12-25T16:30:39Z edit packages/dashboard-ui/index.html
- 2026-12-25T16:30:54Z edit docs/topic--setup-and-workflow.md
- 2026-12-25T16:31:57Z plan recorded: revision 2 (along plan revise): own icons, generator with the ticket, softened claims, strict-build warning predates the issue
- 2026-12-25T16:32:31Z edit .along/ISSUES/bug--site-readme-links-resolve-wrong.md
- 2026-12-25T16:42:08Z test pass (Pre-Commit Quality Gate)
