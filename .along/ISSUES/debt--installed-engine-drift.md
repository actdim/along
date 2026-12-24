---
protocol: along
protocol_version: "4.9.1"
slug: installed-engine-drift
type: debt
status: open
priority: high
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [install, gates]
blocked_by: []
related: [debt--done-archive-month-partition]
---

# Installed engine drifts from its source repository unnoticed

Hooks and the `along` CLI in a live session run the copy installed in `~/.along/bin` (`install.ps1` /
`install.sh` / `along update --global`), while tests and CI import `scripts/` from the repository.
Nothing compares the two, so "the tests pass" says nothing about the gates a session actually runs.

Observed on 2026-12-24 while closing `debt--done-archive-month-partition`:
- the installed engine (copied 2026-12-22) compiled `.along/CONSTRAINTS.md` in the old long format,
  failing the projection gate and the context budget; commits had to go through
  `python scripts/along_exec.py`;
- it only knows flat `ISSUES/done/`: `along wrap` through it would file a closed issue in the wrong place,
  and its predicates (issue_lifecycle, wrap_before_stop) misjudge `done/YYYY/MM/`;
- the version does not identify the code: `~/.along/install-manifest.json` says 4.9.5, the repository
  4.9.1; `along doctor` reports nothing.

With a copy-based install every engine, hook or skill change in this repository needs a global reinstall
before live sessions use it. Users of a release need the opposite guard: an older engine must not
misread or rewrite a repository already migrated to a newer layout.

## Requirements
- REQ-1: The installer MUST record the source commit and a content hash of the installed engine files in `install-manifest.json`.
- REQ-2: `along doctor` MUST report a drift when the installed engine hash differs from the engine files of its recorded source repository.
- REQ-3: The SessionStart hook MUST print one warning line when the session runs in the recorded source repository and the installed engine has drifted.
- REQ-4: The engine MUST refuse state-changing commands, with the update command in the message, when the repository's recorded protocol version is newer than the engine's.
- REQ-5: The installer MUST offer a development mode that links `~/.along` engine files to the source repository's `scripts/` (junction on Windows, symlink on POSIX) instead of copying them.
- REQ-6: `along doctor` MUST show the install mode (copy or linked) and the source path.

## Acceptance Criteria
- [ ] Manifest carries source commit and engine hash after install (REQ-1).
- [ ] Doctor flags a modified source file against a copy install, and is clean after reinstall (REQ-2, REQ-6).
- [ ] SessionStart warns once in the drifted source repository and stays silent elsewhere (REQ-3).
- [ ] An engine older than the repository's protocol version refuses `along wrap` / `along issue done` with the update hint; read-only commands still work (REQ-4).
- [ ] Linked install: an edit in `scripts/` is used by the next hook call without reinstalling; uninstall removes the links only (REQ-5).
- [ ] `docs/topic--setup-and-workflow.md` describes both install modes and the drift warning.
- [ ] Automated tests passing
