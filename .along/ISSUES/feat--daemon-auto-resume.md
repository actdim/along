---
protocol: along
protocol_version: "4.9.1"
slug: daemon-auto-resume
type: feat
status: open
priority: low
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [daemon, resilience, orchestration]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: [feat--failure-remedy-catalog]
---

# Opt-in automatic resume of interrupted daemon runs

When the daemon restarts, `reconcile_orphaned_runs()` in `scripts/alongkit/daemon.py` marks
run records left `running` as `interrupted`. Resuming is manual: a new run record is queued
with `resume: False` by default, and the operator has to ask again from Telegram or the
Dashboard. Runs that died to a VPS reboot or an OOM kill sit idle until someone notices.

Idea taken from agent-harness-next (`--resume-auto`): an interrupted run resumes from its last
completed step on its own, within a retry limit.

## Requirements
- REQ-1: The daemon MUST support an opt-in setting (service config and per-run override) to resume `interrupted` runs automatically after restart.
- REQ-2: An auto-resumed run MUST continue from its last completed step (issue runs via `--resume`, pipeline runs via their checkpoint file), never from the start.
- REQ-3: Auto-resume MUST stop after a configurable number of attempts per run (default 2) and leave the run `interrupted` with a reason.
- REQ-4: Each auto-resume MUST be reported to the operator channel that started the run.
- REQ-5: A run waiting for human input (`needs-input`) MUST NOT be auto-resumed.

## Acceptance Criteria
- [ ] Restart with an interrupted issue run and auto-resume on resumes it with `--resume`; covered by a test.
- [ ] Attempt limit and `needs-input` exclusion covered by tests.
- [ ] `docs/topic--vps-service-and-access.md` documents the setting.
- [ ] Automated tests passing.
