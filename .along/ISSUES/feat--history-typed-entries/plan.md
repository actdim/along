# Plan: Typed, classified and derived change journal (HISTORY, CHANGELOG)

## Prerequisite

- Read `docs/topic--domain-model.md` section 5 (HISTORY chronicle) and `skills/along-history-sync/`.
- Read the history writer in `scripts/alongkit/` used by `along wrap` and `along history append`.
- Record the format change as an ADR (`along-decision-sync`) before source edits.

## Scope & Architecture

Today `.along/HISTORY.md` holds one line per slug: `date - slug - runtime - description - [Session Log](...)`.
Problems: no type, no issue key, three mixed styles, only `along wrap` writes it, and `CHANGELOG.md` is not linked to it.

Decisions:

1. Line format gains `type` (`feat|fix|debt|docs|protocol|gate|migration|release|task`) and `issue` (issue key):
   `date - slug - type - issue - runtime - description - [Session Log](...)`.
2. Append-only. Legacy lines are not rewritten; the parser accepts both and marks legacy lines `type: unknown`.
3. `CHANGELOG.md` gets a managed block generated from typed lines, grouped by milestone and type. Text outside the block is preserved.
4. Gap report in `along-history-sync`: commits that name no issue and have no HISTORY line. Report only.

Non-goals: rewriting old lines, replacing ADRs, changing the ISSUES schema.

## Steps

### Step 1: ADR and schema
- Record ADR for the typed entry format and the managed CHANGELOG block.
- Update `docs/topic--domain-model.md` section 5 with the new line format and enum.

### Step 2: Parser and writer
- Add a history module in `scripts/alongkit/`: parse new and legacy lines, render new lines.
- Route `along wrap` and `along history append` through the same writer.

### Step 3: Validation
- Reject a missing or unknown `type`, and an `issue` key that does not exist (`along issue find`).
- Pass error messages to the user verbatim.

### Step 4: Derived CHANGELOG
- `along changelog render` (or a step in `along-version-bump`) rewrites only the managed block in `CHANGELOG.md`.
- Block markers are explicit HTML comments; a test checks text outside them is unchanged.

### Step 5: Gap detection
- `along-history-sync` reports default-branch commits that name no issue and have no HISTORY line. No writes.

### Step 6: Hermetic tests
- `tests/test_alongkit.py`: legacy and new parse, rejection of bad `type` and unknown `issue`, managed block replacement, gap detection on a fixture git repo.
- No test writes to the real `.along/`.

### Step 7: Docs
- Update the `along-wrap` skill text and the HISTORY section of `.along/PROTOCOL.md`.

## Verification Plan

- `python .along/scripts/test.py` passes.
- `along issue lint` and commit-time `along lint` pass.
- Dry run of `along changelog render` on this repo: diff touches only the managed block.
- `along history append` on a scratch copy of `.along/` produces a valid typed line.

## Requirement -> Step map

| Requirement | Step |
| --- | --- |
| REQ-1 typed entries with issue key | 1, 2, 3 |
| REQ-2 validation in writer | 3 |
| REQ-3 legacy lines untouched | 2, 6 |
| REQ-4 managed CHANGELOG | 4, 6 |
| REQ-5 gap report | 5, 6 |
| REQ-6 ADR first | 1 |

## Risks & Edge Cases

- Legacy lines have no type: CHANGELOG renders them in a separate `unknown` group, not dropped.
- Concurrent appends: the writer keeps the append-only guarantee from the 2026-08-31 concurrency ADR.
- Hand edits inside the managed CHANGELOG block are overwritten on render; markers and this behavior are documented.

## Open questions for the user

1. Is the type enum right, or should it be shorter?
2. CHANGELOG: fully generated, or only the managed block (as planned)?
3. Milestone: issue has none. Which one should it belong to?
