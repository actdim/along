---
protocol: along
protocol_version: "4.9.1"
slug: daemon-run-and-follow
type: feat
status: done
completed: 2026-12-28
priority: high
created: 2026-12-27
updated: 2026-12-28
agent: unknown
tags: [daemon, cli, observability]
blocked_by: []
related: [feat--agent-run-protocol-and-observability, feat--daemon-auto-resume, debt--daemon-run-record-retention, bug--killed-agent-recorded-done, feat--portable-plan-approval]
plan_status: approved
---

# Hand a task to the daemon and follow it from the terminal

## Problem
A task reaches the runner daemon only through Telegram or `POST /api/runs`, which needs a Telegram sign-in. The headless `along daemon start` has no other way in, and `along orchestrate` runs past the daemon. Following a run means reading files in `.along/.daemon/`:

- `along daemon status` shows a task name only. A run that waits for the user looks `idle`.
- `GET /api/runs` answers 500 while an agent works: the list takes the `<id>.agent.json` file for a run.
- The cause of a failure is lost. An agent that is not signed in ends as "finished with status 'failed'", and its stage stays `running`.
- An unknown issue is accepted and then reported as "claimed by another process".
- `along daemon stop` reports success while the worker and its agent keep running, so any status shown after it is false.
- No document answers "how do I give the daemon a task". The REST API appears only in passing, in sections about sign-in, event files and overrides. `along kb-search "give the daemon a task"` returns no document about it, and `"POST /api/runs"` returns the telemetry page first.

All six were reproduced on 2026-12-27 on Linux at `0fa5cea`, with a stand-in for the agent.

## Requirements
- REQ-1: `along daemon run` MUST hand an issue or a pipeline file to the running daemon without Telegram, HTTP or the `dash` packages.
- REQ-2: `along daemon run --resume <run-id>` MUST continue a paused, interrupted or failed run.
- REQ-3: `along daemon runs` MUST show the status, stage, runtime, model, elapsed time, failure cause and next command of each run.
- REQ-4: `--follow` MUST print each stage change until the run ends or needs the user, and its exit code MUST tell the outcome.
- REQ-5: `--json` MUST give the same facts as the text output in a documented shape.
- REQ-6: A failed or timed-out run MUST record the redacted cause and MUST NOT leave its last stage `running`.
- REQ-7: The run list MUST contain run records only.
- REQ-8: The daemon MUST refuse an issue that does not exist, on every entry.
- REQ-9: `along daemon stop` MUST report success only when no worker or agent of this daemon is alive, and MUST record the runs it cut short as `interrupted`.
- REQ-10: One documentation page MUST describe every way to give the daemon a task, with what each way needs and does not do.
- REQ-11: The same page MUST document `/api/runs`: endpoints, body fields, answers, errors, the sign-in with its limit for programs, and one worked example.
- REQ-12: That page MUST be the first document that `along kb-search` returns for a question about giving the daemon a task, and `along daemon --help`, `README.md`, `AGENTS.md`, the CLI reference and the VPS page MUST lead to it.

## Acceptance Criteria
- [x] On a headless daemon an issue is submitted, followed, approved and resumed from the terminal only (test).
- [x] A failing agent's own message appears in `along daemon runs` (test).
- [x] `GET /api/runs` answers 200 while an agent works and after a killed worker (test).
- [x] After `along daemon stop` during a run, in both daemon modes, no worker or agent is alive and the run is `interrupted` (test).
- [x] `docs/topic--cli-reference.md` documents the commands, the JSON fields and the exit codes.
- [x] `docs/topic--daemon-tasks.md` lists every way in and the REST reference; its endpoints and body fields match the served OpenAPI schema (test).
- [x] Five search questions, among them "give the daemon a task" and "daemon REST API", return that page first among documents (test).
- [x] Automated tests passing
