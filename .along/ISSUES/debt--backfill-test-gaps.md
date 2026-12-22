---
protocol: along
protocol_version: "4.9.1"
slug: backfill-test-gaps
type: debt
status: open
priority: low
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# Missing tests found by the AC backfill: python -m alongkit, provenance basename collision, write_policy graph-impact skip

## Problem
The 2026-12-22 AC backfill found working behaviour with no test:
- `python -m alongkit --version` (from `debt--library-modules-runnable-as-scripts`): works, prints the version, but `tests/test_rules.py::test_alongkit_cli_entry_point` runs `cli.py` directly and never exercises `__main__.py`.
- Provenance basename collision (from `feat--kb-source-provenance-and-reconstruction`): round-trip and stale-source tests exist (`tests/test_provenance.py`), a collision test does not.
- `scripts/along_graph_impact.py` skipping `write_policy: manual` docs (from `feat--doc-taxonomy-and-write-policy`): code only.

## Requirements
- REQ-1: Each behaviour above MUST have a hermetic test.

## Acceptance Criteria
- [ ] Test for `python -m alongkit --version`.
- [ ] Test for two sources with the same basename in different folders.
- [ ] Test that graph-impact skips `write_policy: manual` docs.
- [ ] Automated tests passing
