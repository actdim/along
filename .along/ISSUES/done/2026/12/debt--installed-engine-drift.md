---
protocol: along
protocol_version: "4.9.1"
slug: installed-engine-drift
type: debt
status: done
completed: 2026-12-25
priority: high
created: 2026-12-24
updated: 2026-12-25
agent: claude-code
tags: [install, gates]
blocked_by: []
related: [debt--done-archive-month-partition]
plan_status: approved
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

The lag matters only when a change alters the contract between engine and repository state (layout of
`.along/`, a projection format, how a gate reads state) and the repository's state is written by the
newer code before the copy is refreshed. Nothing records that a repository was transformed: it keeps
only `.along/.protocol-version`, and the protocol bump waits for the release. Users of a release need
the same guard: an older engine must not misread or rewrite a repository migrated to a newer layout.

Decision (user, 2026-12-24, replaces "the engine follows the repository" of the same day): stay on the
ordinary install. The installation stands on its own - an installed `along` and installed hooks run
installed code only, in every repository, this one included, with no mix of copy and working tree. No
engine selected by repository and no working-tree hooks: reviewed and dropped as too intricate, and
because it either made a session's gates depend on half-edited code or hid the result of the code under
test. A copy that lags where it matters must stop the agent - refusals in hooks, CLI and the ticket
lifecycle that it cannot route around - and every check is implemented once and called from each place.

## Requirements
- REQ-1: The installer MUST record the source commit, whether the source was dirty, the source's engine tree and a content hash of the installed engine files in `install-manifest.json`.
- REQ-2: In the recorded source repository and its worktrees `along start`, `along wrap`, `along issue done` and `along version-bump` MUST refuse, with the refresh command in the message, while the installed copy is not the source's committed engine; `along doctor` and `along status` MUST report it as an error, and the first prompt of a session MUST state it to the agent.
- REQ-3: An installed `along` and installed hooks MUST run only installed engine code: tool scripts, project-level hook commands and orchestrated `along` calls MUST NOT resolve into a repository's `scripts/`; a working-tree engine MUST refuse a state-changing command on the repository it lives in unless the installed copy is identical to it.
- REQ-4: The engine MUST refuse state-changing commands, and its hooks MUST stop the session (block the prompt, deny writes and commands, let the turn end), with the remedy in the message, when the repository's recorded protocol version is newer than the engine's by any amount, a patch included, when its layout revision is higher than the engine's, or when its version is older than the engine's minimum supported version (remedy `along update`, which stays allowed). An unreadable state file MUST NOT stop anything.
- REQ-5: Every check of this issue (engine against repository, copy against source, working-tree engine on its own repository, the engine hash) MUST be implemented once, in one `alongkit` module, and only called from the router, tool scripts, hooks, lifecycle commands, doctor and the installer.
- REQ-6: `along doctor` MUST show the installed copy's path, its source path and commit, whether it is current, skill folders linked into a checkout, and a merge driver or git hook registered outside the installed engine.
- REQ-7: The installer MUST NOT delete a file reached through a link or outside the owned root when it prunes manifest entries or uninstalls (2026-12-24: `install.ps1 -Symlink` over a copy install deleted 24 tracked files in `skills/`).
- REQ-8: A migration MUST record the number of the latest migration step the migrating engine knows in the repository (`.along/.layout-revision`).

## Acceptance Criteria
- [x] Manifest carries source commit, dirty flag, engine tree and engine hash after install (REQ-1).
- [x] With the copy one engine commit behind, `along start`, `along wrap`, `along issue done` and `along version-bump` refuse in this repository and in a worktree and name the refresh command; they pass after the refresh and with `--force-reason`; doctor and status show an error; a consumer repository is unaffected (REQ-2).
- [x] Under the installed router `along wrap` and `along commit` run the copy's scripts in a repository that has its own `scripts/along_wrap.py`; a project hook install here writes the installed absolute path; `python scripts/along_exec.py wrap` in this repository refuses while the copy differs (REQ-3).
- [x] An engine older than the repository's protocol version, a patch difference included, or than its layout revision refuses `along wrap` / `along issue done` with the remedy; its hooks block the prompt and deny writes and commands, allow reads and Stop; read-only commands still work (REQ-4).
- [x] A repository below the engine's minimum supported version is stopped the same way and `along update` still runs there; one inside the range works; an unreadable state file stops nothing (REQ-4).
- [x] A structural test fails when a version, revision, hash or source comparison of this issue appears outside the one module (REQ-5).
- [x] Doctor output covers a current copy, a lagging copy, a missing source, linked skills and a foreign driver path (REQ-6).
- [x] Installing over a copy install with linked skill folders, and a copy install over linked ones, leaves the source checkout untouched (`git status` clean); uninstall does too (REQ-7).
- [x] A migration and a heal pass write `.along/.layout-revision`; this repository has it (REQ-8).
- [x] `docs/topic--setup-and-workflow.md` describes what runs where, the stops and their messages, the order for a contract change, and what doctor shows.
- [x] Automated tests passing
