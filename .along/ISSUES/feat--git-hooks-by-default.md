---
protocol: along
protocol_version: "4.9.1"
slug: git-hooks-by-default
type: feat
status: open
priority: high
created: 2026-12-28
updated: 2026-12-28
agent: claude-code
tags: [gates, git, install, windows, linux]
blocked_by: []
related: []
plan_status: needs-approval
---

# Along installs its git hooks with the repository setup

## Problem
Setting up Along in a repository installs the agent runtime hooks but not the git hooks. A raw `git commit` then passes with no local check: the runtime hooks do not read command text (ADR-2026-12-23--gates-never-read-command-text), and the commit gates run only in `along commit`, in the opt-in git hooks and in CI. Such a commit is found after the push at the earliest, and not at all in a repository whose CI does not run `along gates check --ci`. The Along repository itself has no git hooks installed.

This is the recorded decision of ADR-2026-09-29--opt-in-git-hooks-supersede-zero-git-hooks. The user wants the opposite default.

A second defect stands in the way: the installed hook runs a fixed Python path. When that path no longer exists, every commit in the repository fails with `No such file or directory` (reproduced on 2026-12-28 in a throwaway repository).

## Requirements
- REQ-1: `along init` and `along update` MUST install the `pre-commit` and `commit-msg` hooks in the git repository they set up, unless the user opted out.
- REQ-2: The user MUST be able to opt out for one run, for one clone and for the whole repository, and a later update MUST respect it.
- REQ-3: Along MUST keep an existing foreign hook and run it first, and MUST NOT write hooks when `core.hooksPath` is set.
- REQ-4: A git hook MUST let the commit through with a visible warning when the Along engine or its Python is missing.
- REQ-5: `along init` and `along update` MUST report what they did with the git hooks.
- REQ-6: The hooks MUST behave the same on Windows and Linux, and in linked worktrees and submodules.

## Acceptance Criteria
- [ ] After `along init` in a new repository, a raw `git commit` without an issue reference is refused (test).
- [ ] After opting out, `along update` does not install the hooks again (test).
- [ ] A repository with its own `pre-commit` hook keeps it working (test).
- [ ] With the engine removed, a commit succeeds and prints a warning (test).
- [ ] Automated tests passing on Windows and Linux
