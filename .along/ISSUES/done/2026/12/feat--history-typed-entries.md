---
protocol: along
protocol_version: "4.9.1"
slug: history-typed-entries
type: feat
status: done
completed: 2026-12-19
priority: medium
created: 2026-12-17
updated: 2026-12-19
agent: claude-code
tags: [history, changelog, journal, protocol]
blocked_by: [bug--worktree-lifecycle-context-gaps]
related: [bug--worktree-lifecycle-context-gaps, feat--along-command-permission-allowlist]
plan_status: approved
---

# Typed, classified and derived change journal (HISTORY, CHANGELOG)

## Problem

`.along/HISTORY.md` is the only first-class change log, but it is weak: one line per slug with no type and no issue key,
three mixed styles of line (`git-reconstructed`, long descriptions, short links), written only by `along wrap`
(so changes made outside the issue flow never appear), and `CHANGELOG.md` (written by `along-version-bump`) is not linked to it.
Key changes to the protocol are hard to find or filter.

## Requirements
- REQ-1: New HISTORY lines MUST carry a `type` from the enum `feat|fix|debt|docs|protocol|gate|migration|release|task` and an `issue` key.
- REQ-2: The writer behind `along wrap` and `along history append` MUST reject a missing or unknown `type`, and an `issue` key that does not exist.
- REQ-3: Existing HISTORY lines MUST NOT be rewritten; the parser MUST accept both old and new formats and mark old lines `type: unknown`.
- REQ-4: `CHANGELOG.md` MUST get a managed block generated from typed HISTORY lines; text outside the block MUST be preserved byte for byte.
- REQ-5: `along-history-sync` MUST report commits that name no issue and have no HISTORY line, as a report only.
- REQ-6: The format change MUST be recorded as an ADR before source edits.

## Acceptance Criteria
- [x] ADR for typed HISTORY entries and the managed CHANGELOG block is recorded
- [x] `docs/topic--domain-model.md` section 5 describes the new line format
- [x] Writer rejects a missing `type` and an unknown `issue` key (REQ-2)
- [x] Legacy lines parse as `unknown` and are untouched by append (REQ-3)
- [x] CHANGELOG managed block renders from typed lines; text outside it unchanged (REQ-4)
- [x] Gap report lists unrecorded commits and writes nothing (REQ-5)
- [x] Hermetic tests cover parse, validation, render and gap detection; no test writes to the real `.along/`
- [x] `python .along/scripts/test.py` passes
