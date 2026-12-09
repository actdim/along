---
protocol: along
protocol_version: "4.9.1"
slug: wrap-commits-foreign-state-projections
type: bug
status: done
completed: 2026-12-09
priority: medium
created: 2026-12-09
updated: 2026-12-09
agent: claude-code
tags: [wrap, closeout, commit, parallel-sessions, projections]
blocked_by: []
related: [bug--wrap-commit-and-antigravity-hooks, bug--stop-gate-empty-writes-fallback]
plan_status: approved
---

# Wrap commits other sessions' edits through state projections and shared attributed files

## Problem

Observed 2026-11-15 in commit `118ca3a` (wrap of `bug--stop-gate-empty-writes-fallback`) while a
second session worked on `feat--git-automerge-protection-and-semantic-merge` in the same
checkout. The wrap auto-commit took that session's uncommitted work: `.along/PROTOCOL.md`
rendered from its uncommitted `skills/along-init/protocol-reference.md`, `docs/decisions/INDEX.md`
linking to its untracked ADR, `llms-full.txt`, and two of its hunks in
`docs/topic--runtime-hooks-and-gates.md`, a file both sessions had edited.

`bug--wrap-commit-and-antigravity-hooks` (2026-11-29, REQ-5) fixed the compiled KB indexes
(`docs/INDEX.md`, `docs/decisions/INDEX.md`, `llms*.txt`): they now pass
`closeout.filter_safe_projections` and are committed only when this wrap wrote them and they have
no dangling links. Checked against the code on 2026-12-09, three paths remain:

1. **State projections are staged unconditionally.** `lifecycle._auto_commit_wrapped_work` and
   `closeout.run_closeout` stage every dirty file in `closeout.WRAP_STATE_PROJECTION_FILES`
   (`.along/ISSUES.md`, `.along/HISTORY.md`, `.along/PROTOCOL.md`) without
   `filter_safe_projections`.
   - `.along/PROTOCOL.md` is written by `along init` / `along update`, not by wrap. Dirtied by
     another session, it is committed ahead of its uncommitted source
     `skills/along-init/protocol-reference.md`, and
     `tests/test_skills_and_scripts.py::test_03b2_protocol_reference_matches_its_source` fails at
     HEAD.
   - `.along/ISSUES.md` links every open issue (`[slug](ISSUES/<key>.md)`). After another
     session creates an issue (an untracked ticket) and the board is recompiled, the wrap commits
     a board that links to a file missing at HEAD (broken relative link, the same class as the
     decisions index REQ-5 fixed). Update 2026-12-09: `along_commit.py` already recompiles the
     board from the git index (`gitgates.sync_index_projections`), so this holds only when the
     commit runs with `-n`, which skips that step.
   - `.along/HISTORY.md` can carry another session's appended lines.
2. **Attributed files are staged whole.** `closeout.resolve_attributed_paths` returns whole
   paths. When another session also edited an attributed file (a shared doc, say), its hunks go
   into this issue's commit unannounced. `along session close` already holds such files back
   (`closeout.plan_closeout`, `held`); `along wrap` does not.
3. The wrap prints `[OK] Automatically committed N file(s)` with no notice that any of this
   happened.

## Requirements
- REQ-1: Wrap and closeout MUST stage `.along/PROTOCOL.md` only when this wrap or closeout wrote
  it, or when its source (`skills/along-init/protocol-reference.md` in this repo, or the
  installed reference elsewhere) is committed or in the same commit; otherwise leave it unstaged
  with a `[Notice]`.
- REQ-2: Wrap and closeout MUST NOT commit `.along/ISSUES.md` with a relative link to a ticket
  that is neither tracked at HEAD nor in the commit set: either recompile the board for the
  commit without those rows, or leave it unstaged with a `[Notice]`. This includes commits made
  with `-n`.
- REQ-3: When another open issue's ledger also attributes an attributed file, wrap MUST NOT
  commit the other session's hunks silently: it stages only this session's changes, or leaves
  the file unstaged, and prints a `[Notice]` naming the file and the other issue.
- REQ-5: Wrap and closeout MUST stage only this wrap's lines of `.along/HISTORY.md`; lines other
  sessions appended stay unstaged.
- REQ-4: The behaviour MUST match between `lifecycle._auto_commit_wrapped_work` and
  `closeout.run_closeout`, and the `next: along commit ... --paths ...` hint MUST list the same
  set the commit would stage.

## Acceptance Criteria
- [x] Hermetic test: a second session dirties `skills/along-init/protocol-reference.md` and
      `.along/PROTOCOL.md`; the first session wraps; the wrap commit contains neither and HEAD
      passes the protocol drift check.
- [x] Hermetic test: a second session creates an untracked issue and the board is resynced; the
      first session's wrap commit has no link to the untracked ticket, also with `--no-verify`.
- [x] Hermetic test: both sessions append to `.along/HISTORY.md`; the first session's wrap
      commit carries only its own line, and the working file keeps both.
- [x] Hermetic test: both sessions edit one shared doc; the first session's wrap commit carries
      none of the second session's hunks, and a `[Notice]` is printed.
- [x] The same cases pass for `along session close`.
- [x] `python .along/scripts/test.py` passes.
