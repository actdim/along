---
protocol: along
protocol_version: "4.9.1"
slug: test-failure-names-persisted
type: feat
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [gates, tests, diagnostics]
blocked_by: []
related: [task--release-v5-0-cut]
milestone: v5.1.0-language-ecosystem-expansion
---

# Test runs record which tests failed and keep the failing output

## Problem
On 2026-12-25 the pre-commit test gate of `along commit` failed once (full run 22:33-22:37, tree `d6c89071`) and the next full run on the same tree passed. Which test failed could not be found afterwards: the gate (`scripts/alongkit/gates.py`, failure branch) prints the runner output to stderr only, and `testruns.record_run` (`scripts/alongkit/testruns.py`) stores `ok`, `mode`, `scope`, tree and times, no test names and no output. `.along/diagnostics/full-suite.log` is not written by the gate. A run started from a hook, `along wrap` or `along version-bump`, or a closed terminal, leaves nothing to investigate a one-off failure with.

## Requirements
- REQ-1: `testruns.record_run` MUST accept optional `failed` (list of test ids) and `log` (path) and store them in the run record when given; existing callers and records stay valid.
- REQ-2: A failed run from every recording source (pre-commit gate, `along test`, `.along/scripts/test.py`, test hook, wrap, bump) MUST store the failing test ids parsed from pytest's summary lines (`FAILED <nodeid>`, `ERROR <nodeid>`); for runners whose output is not recognised the list is empty, never guessed.
- REQ-3: A failed run MUST save the tail of its output to `.along/diagnostics/test-failures/<UTC time>.log` (untracked, the newest N kept) and record that path as `log`.
- REQ-4: The failure message ("automated tests failed") MUST name the failed tests (first few, with a count) and the log path.

## Acceptance Criteria
- [ ] A forced failing run leaves the test ids and a log path in `test_runs.json`, and the log file exists (test).
- [ ] A passing run writes no log and no `failed` field (test).
- [ ] `test-failures/` is git-ignored with the rest of `.along/diagnostics/`.
- [ ] Automated tests passing
