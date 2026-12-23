---
protocol: along
protocol_version: "4.9.1"
slug: ci-job-selection
type: feat
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [ci, devx]
blocked_by: []
related: []
plan_status: approved
---

# CI job selection: workflow_dispatch input, commit-message keyword, VS Code tasks

`.github/workflows/tests.yml` runs all four jobs (`python` 6-cell matrix, `gates`,
`dashboard-ui`, `docker`) on every push to `main`, every PR and every manual run. A manual
run cannot pick a job, and a commit cannot ask for a subset. Running one job means
re-running a job of an older run (`gh run rerun --job`), which stays on that run's commit.

## Requirements
- REQ-1: `tests.yml` MUST accept a `workflow_dispatch` input `jobs` (default `all`) naming one or more jobs (`python`, `gates`, `dashboard-ui`, `docker`, separated by commas or spaces) and MUST run only the named jobs on a manual run.
- REQ-2: On `push` and `pull_request`, only a `[ci: <names>]` marker in the head commit message MUST start jobs, and only the named ones (`all` = every job); without the marker no job MUST run, `gates` included.
- REQ-3: An unknown job name in the input or the marker MUST fail the run with a message listing the valid names.
- REQ-4: `.vscode/tasks.json` MUST provide a task that starts `tests.yml` on GitHub for a chosen job set and ref via `gh workflow run`, and a task that follows the latest run via `gh run watch`.
- REQ-5: `docs/topic--setup-and-workflow.md` (Continuous Integration) MUST describe the input, the commit marker and the VS Code tasks.

## Acceptance Criteria
- [x] `tests.yml` parses as YAML; a `select` job computes per-job flags and every existing job is gated on them. Evidence: structural asserts in the local harness (needs/if/outputs per job, dispatch input default `all`, no `${{ }}` in the script body).
- [x] The selection script, run locally with sample inputs, selects the expected jobs for: no marker (none), `[ci: all]`, `[ci: docker]`, `[ci: python, gates]`, input `all`, input `dashboard-ui docker`, and fails on `[ci: nope]`. Evidence: 13/13 cases (also PR body marker, upper-case `CI:`, two markers, empty `[ci:]`, dispatch ignoring the marker, unknown name in the input). On GitHub, run 51395722645 of commit 297eda08: `select` ran, failed on the `[ci: <names>]` text in the commit message with the expected error, and all four jobs were skipped.
- [x] `.vscode/tasks.json` parses as JSON (JSONC) and keeps the two existing tasks. Evidence: `ConvertFrom-Json` lists 5 tasks and 3 inputs, including the `release` pick entry.
- [x] `docs/topic--setup-and-workflow.md` updated; `along lint` clean.
- [x] Automated tests passing. Evidence: 2885 passed, 33 skipped in the `along commit` gate for 297eda08.
