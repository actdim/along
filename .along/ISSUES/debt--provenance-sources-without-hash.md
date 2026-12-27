---
protocol: along
protocol_version: "4.9.1"
slug: provenance-sources-without-hash
type: debt
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [docs, provenance]
blocked_by: []
related: []
---

# Most tracked doc sources have no hash, so drift is never reported

## Problem
Of 75 `sources` entries in `docs/topic--*.md`, 14 carry a hash. Entries without a hash count as untracked (`scripts/alongkit/provenance.py:60`), so `provenance_drift` cannot report them. Among the 61 are all sources of `topic--runtime-hooks-and-gates.md` (14), `topic--multi-runtime-orchestration.md` (15), `topic--local-inference.md` (13), `topic--agent-run-protocol.md` (11), `topic--declarative-gates-and-traceability.md` (5) and `topic--system-comparisons.md` (3).

The protocol tables describe the gate as covering tracked sources, and nothing tells a reader that these topics are not covered.

## Requirements
- REQ-1: Every `sources` entry in `docs/topic--*.md` MUST carry a hash recorded after a review of the topic, or an explicit marker that it is not tracked.
- REQ-2: `along kb-sync --check` MUST print the number of `sources` entries without a hash.

## Acceptance Criteria
- [ ] `along kb-sync --check` reports zero unmarked entries without a hash.
- [ ] A change to `scripts/alongkit/hooks/engine.py` without a topic update is refused by the gate.
- [ ] Automated tests passing
