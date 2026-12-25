---
protocol: along
protocol_version: "4.9.1"
slug: instruction-ownership-map
type: feat
status: open
priority: low
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [scaffold, install, update]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: [feat--rule-pack-local-overlays]
---

# Instruction ownership map for files Along writes

Along writes agent instructions into many places: the managed block in `AGENTS.md`, the
managed `.along/PROTOCOL.md` reference, `CLAUDE.md`, create-only `.cursor/rules/along.mdc`,
rule packs, runtime hook configs under `.claude`, `.codex`, `.agents`, `.config/opencode`.
Ownership is decided case by case in code: managed markers and the `foreign` check in
`scripts/alongkit/scaffold.py`, header hashes in `scripts/alongkit/rules.py`, the install
manifest in `scripts/alongkit/install.py`. A user cannot see in one place which files Along
may overwrite, which it only creates, and which are theirs.

Idea taken from agent-harness-next (instruction ownership map): one declared table of
instruction files and their owner, used by init, update and doctor.

## Requirements
- REQ-1: Along MUST declare, in one tracked table, every instruction file or block it writes, with its owner: `along` (managed, overwritten), `create-only` (written once, then the user's) or `shared` (managed block inside a user file).
- REQ-2: `along init`, `along update` and the installers MUST read that table instead of hard-coded per-file decisions, with no change in current behavior.
- REQ-3: `along doctor` MUST list each entry with its state (pristine, user-modified, foreign, missing).
- REQ-4: The table MUST be rendered in a `docs/` topic so humans can read who owns what.

## Acceptance Criteria
- [ ] The table covers every file the scaffold, rules and install code writes today; a test fails when code writes a file not in the table.
- [ ] Doctor output shows the ownership states.
- [ ] Docs topic published.
- [ ] Automated tests passing.
