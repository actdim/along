---
protocol: along
protocol_version: "4.9.1"
slug: ci-marker-placeholder-fails-select
type: bug
status: done
completed: 2026-12-23
priority: medium
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [ci]
blocked_by: []
related: [feat--ci-job-selection]
plan_status: approved
---

# Describing the ci marker syntax in a commit message fails the select job

The `select` job of `.github/workflows/tests.yml` (from `feat--ci-job-selection`) takes every
`[ci:` ... `]` span of the head commit message as a marker and fails on an unknown name. A commit
that only describes the syntax with a placeholder fails CI: commit `297eda08` contained the
placeholder `<names>` inside such brackets, and run 51395722645 ended with
`Unknown CI job name(s) in commit message marker [ci: ...]: <names>`, all four jobs skipped. The
same happens with an ellipsis placeholder (commit `25fba002` had one, before the selector existed).

## Requirements
- REQ-1: The selector MUST treat as a marker only a `[ci:` ... `]` span whose content consists of letters, digits, hyphens, commas and whitespace; other spans (placeholders such as `<names>` or `...`) MUST be ignored, with a notice in the job log naming them.
- REQ-2: A marker that matches REQ-1 and names an unknown job (a typo such as `pyhton`) MUST still fail the `select` job, as before.

## Acceptance Criteria
- [x] Local selector harness: the 13 earlier cases still pass; placeholder `<names>` and `...` spans are ignored (no jobs, exit 0, notice printed); a placeholder next to a real marker leaves the real marker in effect; a typo still exits 2. Evidence: 18/18 cases (also `[ci: python; gates]` ignored with a notice).
- [x] `docs/topic--setup-and-workflow.md` states the allowed marker characters.
- [x] Automated tests passing. Evidence: the `along commit` gate for 9013aeae ran the suite green.
