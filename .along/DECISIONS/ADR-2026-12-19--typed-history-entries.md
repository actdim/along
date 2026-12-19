---
protocol: along
slug: typed-history-entries
type: decision
title: "Typed HISTORY entries and a managed CHANGELOG journal block"
date: 2026-12-19
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-19--typed-history-entries - Typed HISTORY entries and a managed CHANGELOG journal block

- Date: 2026-12-19
- Status: accepted
- Context: HISTORY.md lines carry no type or issue key, three writers use different styles, and CHANGELOG.md is not linked to HISTORY.
- Decision: New HISTORY lines are 'date - slug - type - issue-key - runtime - summary - link' with type in feat|fix|debt|docs|protocol|gate|migration|release|task and an existing issue key; legacy lines are never rewritten and parse as type unknown; CHANGELOG.md gets one generated block between ALONG-HISTORY HTML comment markers, built from typed lines grouped by milestone and type; along-history-sync reports gaps without writing.
- Consequences: Writers reject a missing or unknown type and an unknown issue; session create skips HISTORY when no issue resolves; hand edits inside the CHANGELOG block are overwritten; legacy lines are counted, not listed, in CHANGELOG.
