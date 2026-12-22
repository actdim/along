---
protocol: along
protocol_version: "4.9.1"
slug: provenance-accept-basename-ambiguity
type: bug
status: done
completed: 2026-12-23
priority: low
created: 2026-12-22
updated: 2026-12-23
agent: claude-code
tags: []
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: [debt--backfill-test-gaps]
plan_status: approved
---

# kb-sync --accept-drift with a bare basename or a short suffix accepts every matching source

## Problem
`scripts/alongkit/provenance.py::accept` matches a requested source by full path, by basename, or by `raw_norm.endswith(t)`. A topic that tracks `a/notes.md` and `b/notes.md` gets both hashes accepted for `--accept-drift <topic> notes.md`, although the user reviewed one. The suffix test has no path-separator boundary either: requesting `a/notes.md` also matches a source `xa/notes.md`. Pinned by `tests/test_provenance.py::TestProvenanceBasenameCollision::test_accept_by_bare_basename_reports_every_match` (found by `debt--backfill-test-gaps`).

## Requirements
- REQ-1: When a requested source matches more than one tracked source, `accept` MUST refuse and list the candidates instead of accepting them all.
- REQ-2: Suffix matching MUST respect a `/` boundary.

## Acceptance Criteria
- [x] `--accept-drift <topic> notes.md` with two `notes.md` sources fails and names both; the test above is updated.
- [x] `a/notes.md` no longer matches `xa/notes.md`; a test covers it.
- [x] Automated tests passing
