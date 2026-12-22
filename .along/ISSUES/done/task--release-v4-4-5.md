---
protocol: along
protocol_version: "4.4.4"
slug: release-v4-4-5
type: task
status: done
completed: 2026-10-05
priority: high
created: 2026-10-05
updated: 2026-10-05
agent: claude-code
tags: [release]
blocked_by: []
related: []
---

# Release v4.4.5: Windows hook path and cached runtime venv fixes

Patch release v4.4.5 shipping the Windows hook path, hook fail-open and cached runtime venv fixes from 59c0c51c (bug--windows-hook-fail-open, debt--cached-runtime-venv). Released in e2f31722.

## Acceptance Criteria
- [x] Release commit and tag v4.4.5 created (evidence: tag v4.4.5 -> e2f31722 "release: v4.4.5 - bump version and release reconciliation")
- [x] The release contains the hook fixes (evidence: `git merge-base --is-ancestor 59c0c51c v4.4.5` succeeds)
- [x] CHANGELOG entry for v4.4.5 (evidence: CHANGELOG.md line 322 "## v4.4.5 - 2026-10-05")
