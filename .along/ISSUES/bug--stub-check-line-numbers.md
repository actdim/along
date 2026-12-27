---
protocol: along
protocol_version: "4.9.1"
slug: stub-check-line-numbers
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

# Scaffold check reports line numbers without the front matter

## Problem
`along start` on an unfilled ticket reports `Line 4: Contains template placeholder text`, while the text is on line 17 of the file. `is_issue_stub` (`scripts/alongkit/entities/stubs.py:50`) counts lines from the body, after the front matter.

## Requirements
- REQ-1: `is_issue_stub` MUST report line numbers of the issue file, front matter included.

## Acceptance Criteria
- [ ] The reported line number points at the placeholder in the file (test).
- [ ] Automated tests passing
