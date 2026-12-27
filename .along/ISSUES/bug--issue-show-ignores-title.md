---
protocol: along
protocol_version: "4.9.1"
slug: issue-show-ignores-title
type: bug
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [cli, issues]
blocked_by: []
related: []
---

# along issue show prints a title derived from the slug

## Problem
`along issue create feat title-kept-here --title "Hello World Title"` writes the title only as the body heading. `along issue show title-kept-here` and its `--json` output then print `Title kept here`, built from the slug. The session blackboard uses the same derived title, while `along brief` reads the heading.

## Requirements
- REQ-1: `along issue show` MUST print the body's level-one heading as the title when front matter has no `title`.
- REQ-2: `along start` MUST store the same title in the session blackboard.

## Acceptance Criteria
- [ ] `create` with `--title` followed by `show --json` returns the given title (test).
- [ ] Automated tests passing
