---
protocol: along
protocol_version: "4.9.1"
slug: wrap-force-commit-silent-fail
type: bug
status: open
priority: medium
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [wrap, gates]
blocked_by: []
related: [bug--dockerfile-version-check-fails]
---

# along wrap --force-reason exits 0 but its commit is refused by the stub gate on unchecked criteria

Seen on 2026-12-24 closing `bug--dockerfile-version-check-fails`. The issue had two unchecked acceptance criteria, so plain `along wrap` refused (as designed). With the user's approval it was rerun as `along wrap <slug> --summary "..." --no-decisions --force-reason "..."`:

- wrap moved the issue to `ISSUES/done/`, wrote the session log and the HISTORY line, synced `ISSUES.md`, ran the pre-commit quality gate, printed `Staging specified paths: ...`, and exited **0**;
- no commit was created, and the closing files were left uncommitted in the working tree;
- wrap printed no error and no `committed <sha>` line.

Running the same commit by hand (`along commit -i <slug> --paths ...`) showed the cause: the Pre-Commit Quality Gate "Issue Stub Detected" rejects `ISSUES/done/<key>.md` because of the same unchecked `- [ ]` items. `--force-reason` lifts wrap's own completion validation, but not this commit-time check, and wrap drops the refusal silently.

Effect: the issue looks closed (file in `done/`, HISTORY line), but nothing is committed. The Stop gate or the next `along start` then trips over the leftovers, and the caller believes wrap succeeded.

## Requirements
- REQ-1: When `along wrap` cannot create its closing commit, it MUST exit non-zero and print the commit refusal verbatim.
- REQ-2: A wrap that passes `--force-reason` MUST either have its closing commit accepted by the stub gate for the unchecked criteria it forced past (the reason recorded), or refuse before it changes any file.

## Acceptance Criteria
- [ ] A test reproduces wrap with `--force-reason` on an issue with an unchecked criterion and asserts a commit is made, or a non-zero exit with the gate message and no moved files
- [ ] A test asserts that a refused wrap commit yields a non-zero exit
- [ ] Automated tests passing
