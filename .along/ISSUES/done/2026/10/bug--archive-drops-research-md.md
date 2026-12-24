---
protocol: along
protocol_version: "4.4.6"
slug: archive-drops-research-md
type: bug
status: done
completed: 2026-10-10
priority: high
created: 2026-10-07
updated: 2026-10-10
agent: claude
tags: [session, archive, blackboard]
milestone: v4.5.0-multi-user-merge-automation
blocked_by: []
related: [task--release-v4-4-7]
---

# Blackboard archive drops research.md

## Problem

`lifecycle.archive_and_purge` -> `write_session_record` writes the plan, the attributed
files table and the execution trace of a blackboard into its session log, then
`session.purge_session` removes `.along/.session/<slug>/` with `shutil.rmtree`.
`research.md` (and any other file a role-based run leaves there, e.g. `reviews/step-N.md`
if not already covered) is not carried into the record, so its content is gone for good:
`.along/.session/` is not tracked by git.

Observed during the `task--release-v4-4-7` closeout (2026-10-07): both archived blackboards
held scaffold-only `research.md`, so nothing was lost that time, but real research findings
would be.

## Requirements

- REQ-1: `write_session_record` includes `research.md` when it differs from the scaffold
  (section "Research"), and every other non-scaffold file of the blackboard (reviews, notes),
  or lists them with content.
- REQ-2: The purge refuses (or keeps the blackboard) when a file of the blackboard is neither
  archived nor a known scaffold: nothing leaves `.along/.session/` unrecorded.
- REQ-3: Same path for `along wrap`, `along scratch purge`, `along issue done`, `along session close`.

## Acceptance Criteria
- [x] Hermetic test: blackboard with edited research.md -> purge -> session log contains it (evidence: tests/test_session_records.py::test_edited_research_is_preserved_in_session_log, tests/test_lifecycle_wrap.py::test_01b_wrap_preserves_edited_research_in_session_log)
- [x] Unknown non-scaffold file blocks the purge with a clear message (evidence: scripts/alongkit/session.py::unrecorded_files; tests/test_session_records.py::test_unknown_non_scaffold_file_blocks_scratch_purge, ::test_unknown_non_scaffold_file_blocks_issue_done)
- [x] Automated tests passing (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed)
