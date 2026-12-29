---
protocol: along
protocol_version: "4.9.1"
slug: worktree-links-not-ignored-posix
type: bug
status: done
completed: 2026-12-29
priority: high
created: 2026-12-27
updated: 2026-12-29
agent: unknown
tags: [worktree, linux]
blocked_by: []
related: []
plan_status: approved
---

# Linked dependencies in a worktree show as untracked on Linux and block wrap

## Problem
On POSIX a worktree gets `.venv` and `node_modules` as symlinks. The usual ignore patterns `.venv/` and `node_modules/` match directories only, so git lists both links as untracked. This repository's own `.gitignore` uses these patterns.

Effects (5.0.0):
- `along wrap <slug>` refuses: `the issue's worktree holds work not in this branch: 2 uncommitted change(s)`, with all work merged and committed.
- `along worktree remove <slug>` refuses without `--force`.
- `git add -A` in the worktree stages both links, which hold absolute paths of the host.

Reproduction: ignore `.venv/` and `node_modules/`, create both folders, `along start <slug> --worktree`, commit in the worktree, `along worktree merge <slug>`, commit, `along wrap <slug>`.

Cause: `worktree.py` creates the links (`scripts/alongkit/worktree.py:237-245`), while `_ensure_git_exclude` (line 505) excludes only Along's own paths.

On Windows the links are junctions, which git ignores as directories (checked 2026-12-27). An account that may create symlinks gets real ones, so the same defect is expected there; that was not run.

## Requirements
- REQ-1: `along worktree create` MUST exclude every dependency link it creates from git status in the worktree.
- REQ-2: `along wrap` and `along worktree remove` MUST NOT count dependency links created by Along as uncommitted work.

## Acceptance Criteria
- [x] On Linux, with directory-only ignore patterns, `git status` in a new worktree lists no dependency link (test).
- [x] merge, commit and wrap of a worktree issue pass without `--force` or `--force-reason` (test).
- [x] Automated tests passing
