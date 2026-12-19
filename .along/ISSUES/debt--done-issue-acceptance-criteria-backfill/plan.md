# Plan: backfill acceptance criteria in legacy done issues

Status: draft, low priority. Can run after the 5.0.0 cut if time is short.
Issue: `debt--done-issue-acceptance-criteria-backfill`.

## 1. Current state (2026-12-19)
`along doctor` reports 0 errors and 138 warnings. Categories observed in the output (one issue can fall in more than one):
- About 51 issues in `.along/ISSUES/done/` with no `## Acceptance Criteria` section. Examples: `feat--along-update-auto-installs-runtime-hooks`, `feat--executable-along-wrap-engine`, `task--release-v4-4-*` family.
- About 12 issues with template text left in: `Describe the feature, requirements, and background context here.` and default items `Task requirement 1`. Examples: `docs--ground-topic-based-docs`, `feat--deterministic-entity-cli-and-powershell-escaping-resilience`, `feat--documentation-blast-radius-sync`, `feat--self-diagnostics-and-feedback-subsystem`, `task--release-v4-4-10`, `task--release-v4-4-5`.
- About 62 unchecked boxes in closed issues. Examples: `feat--agent-run-protocol-core` (OTLP exporter, OpenObserve/Aspire e2e, artifact offloader), `feat--doc-taxonomy-and-write-policy`, `feat--kb-source-provenance-and-reconstruction` (13 open items).
Counts are from the doctor output; the categories overlap, so do not add them.

## 2. Classification (do first, no edits yet)
For each done issue with a warning, pick one class:
- Stub: template text only, never implemented. Action: close as cancelled.
- Legacy record: real work done before the AC convention existed. Action: add a short `## Acceptance Criteria` note "Legacy record, pre-convention. Evidence: <commit or session log>".
- Real but unverified: boxes unchecked and the work is in the code. Action: check each box only with a test name or file path as evidence. If evidence is missing, reopen the issue as a new one.
- Real and incomplete: a unchecked item is not implemented. Action: do not tick it. Open a new issue for the missing work, link it, and leave the original as done with the note.

The third and fourth classes matter most. `feat--agent-run-protocol-core` lists an OpenObserve/Aspire end-to-end check that has no evidence in the repo; it belongs to `feat--otlp-grpc-transport`.

## 3. Steps
1. Generate the list: run `along doctor` and save the issue-hygiene section to the scratchpad. Sort by class.
2. Stubs: `along issue done <slug> --status cancelled` for each (keeps the record, no deletion).
3. Legacy records: edit the issue file with the Edit tool; add the AC note. Do not invent criteria.
4. Real but unverified: for each unchecked item, locate the test or code (`grep`, the test file name). Tick the box and add the reference in the same line. No tick without a reference.
5. Real and incomplete: `along issue create` a new issue for each missing piece, link it with `related:`, leave the original done.
6. Re-run `along doctor`. Target: 0 issue-hygiene warnings. Record the count before and after in the issue.
7. Run `along issue lint` to confirm the section contracts.

## 4. Gates
- No `done/` issue may keep the template placeholder text.
- Every ticked box has a reference.
- `along doctor` has 0 errors.
- Test suite green (the change touches only markdown, but the gate runs anyway).

## 5. Risks
- Ticking boxes by reading the issue title instead of the code would repeat the original problem. The reference rule in step 4 is the control.
- A large batch edit can break the projection `ISSUES.md`. Run `along issue sync` after the batch, do not hand-edit the projection.
