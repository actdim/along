---
protocol: along
protocol_version: "4.9.1"
slug: telemetry-spool-not-gitignored
type: bug
status: done
completed: 2026-12-25
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [telemetry, git, security]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: [feat--run-telemetry-projection]
parent: feat--agent-run-protocol-and-observability
plan_status: approved
---

# Telemetry WAL spool .along/telemetry/spool/ is not git-ignored and can be committed

## Problem

`scripts/alongkit/telemetry/spool.py` buffers spans in `.along/telemetry/spool/<run_id>.wal`
when the OTLP collector is unreachable. `git check-ignore` on that path reports it as not ignored
(checked 2026-12-25 in this repo): the root `.gitignore` ignores `.along/diagnostics/`,
`.along/.daemon/`, `.along/.session/` and `.along/artifacts/`, but not `.along/telemetry/`.
Spans carry commands, paths and attributes; a collector outage can therefore put telemetry into
a commit. Unknown: whether consumer repos scaffolded by `along init` get an ignore rule, and
whether `[gate: untracked-exports]` catches the path.

## Requirements
- REQ-1: `.along/telemetry/` MUST be git-ignored in this repo and in repos scaffolded or refreshed by `along init`.
- REQ-2: The commit-time checks (`along lint` / pre-commit) MUST refuse a staged file under `.along/telemetry/`.

## Acceptance Criteria
- [x] `git check-ignore .along/telemetry/spool/x.wal` succeeds here and in a freshly scaffolded repo.
- [x] Staging a file under `.along/telemetry/` is refused by the commit-time gate.
- [x] Automated tests passing (`python .along/scripts/test.py -q`).
