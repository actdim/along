---
protocol: along
protocol_version: "4.9.1"
slug: change-impact-test-selection
type: feat
status: open
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [testing, code-graph, performance]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: [bug--affected-mode-test-live-tree]
---

# Change-impact test selection for target repositories, unknown means full suite

The `affected` test policy exists (`scripts/alongkit/verify.py`, `TESTS_AFFECTED`), and
`along test` hands the attributed files to the runner via `ALONG_ATTRIBUTED_FILES`
(`affected_files()` in `scripts/alongkit/lifecycle.py`). The actual mapping from changed
files to tests lives only in THIS repository's own runner, `.along/scripts/test.py`
(`_resolve_affected_tests`, import graph plus guard tests, full-suite fallback). A target
repository on npm, cargo, dotnet or plain pytest gets no selection: `affected` there either
runs everything or depends on a hand-written runner.

Idea taken from agent-harness-next (ChangeImpact): selection is a shared engine, and any file
it cannot map is classified `unknown`, which forces the full suite. A selection never
silently shrinks to zero.

## Requirements
- REQ-1: Along MUST provide a shared selection engine in `scripts/alongkit/` that maps changed files to test targets using the code graph (`along graph-impact`) where it is available and per-ecosystem conventions otherwise.
- REQ-2: Any changed file the engine cannot map MUST be classified `unknown`, and one `unknown` file MUST force the full suite.
- REQ-3: Configuration, lockfile, CI and test-infrastructure changes MUST always force the full suite.
- REQ-4: The selection and its reason (mapped targets, unknown files, forced-full reason) MUST be printed and recorded with the test run in `testruns`.
- REQ-5: `.along/scripts/test.py` MUST use the shared engine instead of its private mapping, with no loss of current behavior.

## Acceptance Criteria
- [ ] Selection works for at least pytest and one JS runner (vitest or jest) in a fixture repo.
- [ ] An unmapped change forces the full suite; covered by a test.
- [ ] Run records in `testruns` carry the selection reason.
- [ ] `docs/` topic on testing updated.
- [ ] Automated tests passing.
