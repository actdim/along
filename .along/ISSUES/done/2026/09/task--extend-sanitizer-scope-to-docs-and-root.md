---
protocol: along
protocol_version: "2.2.11"
slug: extend-sanitizer-scope-to-docs-and-root
type: task
status: done
priority: medium
created: 2026-09-01
updated: 2026-09-01
completed: 2026-09-01
agent: antigravity
tags: [migration, typography, sanitizer]
parent: debt--protocol-quality-audit-remediation
milestone: v1.3.0-knowledge-base-and-graph
blocked_by: []
related: []
---

# Extend typography sanitizer scope to docs/ and root agent context files

Step 5 of migrate_protocol.py extended to cover docs/ and AGENTS.md/README.md.
Three behavioral tests added. All 27 migration tests pass.

## Acceptance Criteria
- [x] Legacy record, closed before the acceptance-criteria convention. Delivered in 7b132cd3 (fix(migration): extend Step 5 typography scope to docs/ and AGENTS.md/README.md).