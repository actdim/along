---
protocol: along
protocol_version: "4.4.11"
slug: ground-topic-based-docs
type: docs
status: done
completed: 2026-10-13
priority: high
created: 2026-10-13
updated: 2026-10-13
agent: antigravity
tags: [docs, architecture, knowledge-base, tf-idf, topic-based]
blocked_by: []
related: []
---

# Ground Topic-Based Knowledge Base and TF-IDF Architectural Foundations

Reframe the Knowledge Base doc from the "LLM-Wiki" hype to topic-based authoring (DITA, Diataxis) and classical TF-IDF retrieval, and state why the naive LLM-Wiki model was rejected. Done in ebb664b3 (docs/topic--llm-wiki-architecture.md rewritten, catalogs recompiled).

## Acceptance Criteria
- [x] `docs/topic--llm-wiki-architecture.md` explains the failure modes of naive LLM-Wiki and the topic-based alternative (evidence: docs/topic--llm-wiki-architecture.md sections "1. Why Topic-Based Architecture?" and "The Three Failure Modes of Naive LLM-Wiki in Codebases", commit ebb664b3)
- [x] TF-IDF / Karen Sparck Jones retrieval lineage documented (evidence: docs/topic--llm-wiki-architecture.md section "3. Fast Retrieval Mechanics & 50-Year IR Foundations (TF-IDF & Karen Sparck Jones)")
- [x] System comparison points to the rejected naive LLM-Wiki model (evidence: docs/topic--system-comparisons.md line 83)
