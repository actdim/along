---
protocol: along
protocol_version: "4.9.1"
slug: failure-remedy-catalog
type: feat
status: open
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [resilience, gates, diagnostics]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: [feat--gate-profile-floor]
---

# Catalog of known failure modes with verified remedies (FMEA)

Agents hit the same failures again and again: a gate denial they misread, a test runner
that exits 5 with no tests, a hook that is not installed, a projection conflict. Today the
knowledge lives in scattered places: remediation strings in `scripts/alongkit/commands/doctor.py`,
denial records in `along gates denials`, incident logs in `.along/diagnostics/`. Nothing tells
an agent "this symptom has a remedy that worked before", and nothing stops it from retrying
the same broken approach a fifth time.

Idea taken from agent-harness-next (its FMEA catalog): a versioned catalog of failure modes,
each with symptom, cause and a remedy that was verified, plus a hard rule of two attempts,
then a root-cause write-up instead of a third blind retry.

## Requirements
- REQ-1: Along MUST keep a catalog of failure modes in the repository (built-in entries shipped with Along, plus repo-local entries under `.along/`), each entry carrying `id`, symptom match (gate id, exit code or message pattern), cause, remedy and the date it was last verified.
- REQ-2: A gate denial and a failed `along test` / `along build` MUST print the matching catalog entry (id and remedy) when one matches.
- REQ-3: When the same failure id repeats twice in one session, Along MUST tell the agent to stop retrying and write a root-cause note, and MUST create or update an issue tagged `risk` on the third occurrence.
- REQ-4: `along doctor` remediation strings MUST move into the catalog so there is one source for remedies.
- REQ-5: A remedy that resolved the failure MUST be recordable (`along remedy confirm <id>` or equivalent) so the verified date stays honest.

## Acceptance Criteria
- [ ] Catalog format documented in `docs/topic--domain-model.md` or its own topic doc.
- [ ] At least the doctor remediations and the five most frequent denials from `along gates stats` are catalogued.
- [ ] Gate denial output shows the matching entry; covered by a test.
- [ ] Repeat detection (2 attempts, then RCA, then `risk` issue) covered by a test.
- [ ] Automated tests passing.
