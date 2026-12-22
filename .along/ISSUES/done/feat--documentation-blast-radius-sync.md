---
protocol: along
slug: documentation-blast-radius-sync
type: feat
status: done
completed: 2026-09-01
priority: high
created: 2026-09-01
updated: 2026-09-01
agent: antigravity
tags: [protocol, llm-wiki, code-review-graph, blast-radius, docs]
milestone: v2.1.0-along
blocked_by: []
related: []
---

# Documentation Blast Radius & LLM-Wiki Synchronization

After code changes agents must map affected symbols to `docs/topic--*.md` articles and update them before finishing. 824f98b8 added this rule to the protocol, the completion checklist, the along-wrap and along-team skills, and documented the pipeline in the Knowledge Base.

## Acceptance Criteria
- [x] Protocol carries the Doc Blast Radius rule and checklist step (evidence: .along/PROTOCOL.md lines 84 and 112, introduced in 824f98b8)
- [x] Code-graph-to-wiki synchronization documented (evidence: docs/topic--llm-wiki-architecture.md section "8. Documentation Blast Radius & Code-Graph-to-Wiki Synchronization")
- [x] along-wrap and along-team skills updated with the doc-parity check (evidence: commit 824f98b8 changes skills/along-wrap/SKILL.md and skills/along-team/SKILL.md)
