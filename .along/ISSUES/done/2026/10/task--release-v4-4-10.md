---
protocol: along
protocol_version: "4.4.9"
slug: release-v4-4-10
type: task
status: done
completed: 2026-10-11
priority: high
created: 2026-10-11
updated: 2026-10-11
agent: claude-code
tags: [release]
milestone: v4.5.0-multi-user-merge-automation
blocked_by: []
related: []
---

# Release v4.4.10

Patch release v4.4.10 through `scripts/along_version_bump.py patch -cp` (gates, version bump, CHANGELOG, release commit, tag, push), then reinstall the global copy so the live hooks run the fixed code. Released in 1ba8bf3b; task closed in 7ff72428.

## Acceptance Criteria
- [x] Release commit and tag v4.4.10 created (evidence: tag v4.4.10 -> 1ba8bf3b "release: v4.4.10 - bump version and release reconciliation")
- [x] CHANGELOG entry for v4.4.10 (evidence: CHANGELOG.md line 269 "## v4.4.10 - 2026-10-11")
