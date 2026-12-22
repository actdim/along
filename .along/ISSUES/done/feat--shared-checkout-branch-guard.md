---
protocol: along
protocol_version: "4.9.1"
slug: shared-checkout-branch-guard
type: feat
status: done
completed: 2026-12-22
priority: high
created: 2026-12-20
updated: 2026-12-22
agent: claude-code
tags: [gates, risk, git]
blocked_by: []
related: [task--release-v5-0-cut, feat--pi-custom-endpoint-support]
plan_status: approved
---

# Gate: forbid branch creation and HEAD switches in a shared checkout

## Problem

Nothing in the protocol or the gates stops an agent from switching the branch of the
checkout it shares with other agents. The gates watch working-tree cleanliness, issue
binding and plan approval, but a `git checkout -b <name>` passes every one of them.

Incident (2026-12-19 .. 2026-12-20):

1. 2026-12-19 23:27 - a session working on `task--release-v5-0-cut` was asked to "commit
   and push" its issue files. It applied a generic harness rule ("on the default branch,
   branch first"), ran `git checkout -b feat/release-5-0-planning` in the main checkout
   and committed there. The user never asked for a branch.
2. The checkout is shared. Every other agent working in it (including the one on
   `feat--pi-custom-endpoint-support`) silently moved to that branch too: six more
   commits landed on it over the next 18 hours instead of on `main`, and one was never
   pushed.
3. Nobody noticed until the user looked at the branch name. Recovery needed a manual
   audit (merge-base, origin/main push times, unpushed commits, uncommitted work of a
   stopped agent) and a fast-forward of `main`.

The protocol already has the right tool for isolated branch work: `along worktree create
<slug>` (and `along start --worktree`) gives a separate checkout. Switching HEAD of the
shared checkout is never needed for that.

Root causes:
- No protocol rule says "commit on the branch that is checked out; never switch it".
  Generic runtime advice (branch first on the default branch) fills the gap.
- No PreToolUse gate inspects git commands that move HEAD.
- No check notices that the branch changed under a bound session.

## Requirements
- REQ-1: The managed protocol block in `AGENTS.md` and `.along/PROTOCOL.md` MUST state that agents commit on the branch that is checked out, MUST NOT create-and-switch or switch branches in a shared checkout unless the user asks in chat, and use `along worktree create` / `along start --worktree` for isolated branch work. The rule MUST say it overrides generic runtime advice such as "branch first on the default branch".
- REQ-2: A PreToolUse gate `[gate: head-switch-protection]` MUST deny shell commands that move HEAD of the main checkout to another branch or commit: `git checkout <ref>`, `git checkout -b|-B|--orphan`, `git switch` (any form), `git branch -m|-M` of the current branch, `git checkout --detach`, also behind `git -C <path>`, `cd <dir> &&`, `;`/`&&`/`||` chains, and in both bash and PowerShell, using `scripts/alongkit/hooks/shellparse.py` (quote-aware, no regex-only matching).
- REQ-3: The gate MUST allow file restores that do not move HEAD: `git checkout -- <paths>`, `git checkout HEAD -- <paths>`, `git restore`, plus read-only commands (`git branch`, `git branch -vv`, `git log <ref>`). Creating a branch without switching (`git branch <name>`) is allowed.
- REQ-4: The gate MUST NOT fire inside a worktree created by `along worktree create` (its own checkout), and MUST report in its denial message the current branch, the target, and the sanctioned alternative (`along worktree create <slug>`).
- REQ-5: Bypass MUST follow the existing gate bypass flow (user reply after the denial, then `along gates ack` / `--force-reason`), and be recorded in `along gates stats`.
- REQ-6: `along start <slug>` MUST record the checked-out branch in the session state; `along commit` MUST refuse to commit when the current branch differs from the recorded one, naming both branches (this catches a switch made by another agent or outside any hook-enabled runtime).
- REQ-7: The Stop gate MUST warn (not deny) when the branch of a bound session differs from the recorded one, so the drift surfaces at the end of the turn that caused it.
- REQ-8: Runtimes without hook support MUST get the same rule through REQ-1 text and the `along doctor` enforcement level output; `along doctor` MUST list the new gate.
- REQ-9: `docs/topic--runtime-hooks-and-gates.md` MUST document the gate, its allowed forms and the worktree alternative; the gate list in the `AGENTS.md` managed block MUST include it.

## Acceptance Criteria
- [x] Protocol text (REQ-1) present in the managed `AGENTS.md` block and `.along/PROTOCOL.md`, refreshed by `along init`.
- [x] Gate denies every form in REQ-2, including chained, `git -C` and PowerShell variants (table-driven tests).
- [x] Gate allows every form in REQ-3 (table-driven tests).
- [x] Gate is silent inside a linked worktree checkout (hermetic test with a real temp repo).
- [x] Denial message names current branch, target and `along worktree create <slug>`.
- [x] `along start` records the branch; `along commit` refuses on branch mismatch with both names. Tests cover `session.record_branch` / `branch_drift` and the `commit-msg` layer; the `along_commit.py` call site has no dedicated subprocess test.
- [x] Stop gate warns on branch drift (hermetic test).
- [x] `along doctor` lists the gate; docs updated (REQ-9).
- [x] Automated tests passing (`tests/test_head_switch_gate.py`, gate catalogue, traceability, docs and friction suites; full suite run at commit).
