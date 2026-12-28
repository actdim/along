---
protocol: along
slug: daemon-tasks
title: "Give the Daemon a Task: Terminal, Launch File, REST API, Telegram"
type: guide
created: 2026-12-28
updated: 2026-12-28
tags: [daemon, task, run, rest-api, cli, pipeline, telegram, observability]
sources:
  - path: scripts/alongkit/daemon_runs.py
  - path: scripts/alongkit/daemon.py
  - path: scripts/alongkit/commands/daemon.py
  - path: dashboard/api/runs_api.py
  - path: dashboard/schemas/runs.py
---

# Give the Daemon a Task: Terminal, Launch File, REST API, Telegram

The runner daemon takes a task, starts the agent runtime you configured, and keeps a record of
every run. This page lists every way to give it a task, how to follow the run, and the full
`/api/runs` reference. Installing the daemon as a service is described in
[VPS Service Mode](./topic--vps-service-and-access.md).

## 1. Ways to give the daemon a task

| Way | Needs | Does not do |
| :--- | :--- | :--- |
| Terminal: `along daemon run <slug>` | A running daemon | Start the daemon |
| Launch file: `along daemon run --pipeline <name>` | A running daemon, a file in the repository, an `inference:` endpoint for agent stages | Start by itself when the file appears |
| REST API: `POST /api/runs` | `along serve`, the `dash` packages, an operator signed in through Telegram | Serve programs (there is no API token) or work under `along daemon start` |
| Telegram: `/run <slug>`, `/task "<title>"` | A bot token and an operator id | Approve a plan |
| Without the daemon: `along orchestrate <slug>` | Nothing running | Appear in `along daemon runs`; it ends with the terminal |

`along daemon start` runs the daemon alone. `along serve` runs the same daemon together with the
REST API and the dashboard. The terminal commands work with both.

## 2. Give the daemon a task from the terminal

### First run

1. Choose the agent runtime: `along config set --runtime claude-code`.
2. Give the agent access to a model. Claude Code uses the ACP transport by default, which needs an
   `inference:` endpoint in `~/.along/config.yaml` ([Host Local Inference Endpoints](./topic--local-inference.md)).
   To run issues with the harness's own command and sign-in instead, set the one-shot transport in
   `.along/config.yaml`. The [routing rule](./topic--multi-runtime-orchestration.md#routing-rule-normative)
   says which processes may use which access.

   ```yaml
   runtimes:
     claude: { transport: oneshot }
   ```

3. Start the daemon: `along daemon start`.
4. Give it an issue that exists in `.along/ISSUES/` and follow the run:

   ```text
   $ along daemon run add-hello-file --model sonnet --follow
   -> run-1798394685-d413886a queued: add-hello-file
   00:00  scout      running      claude/sonnet
   00:04  scout      passed
   00:04  architect  running      claude/sonnet
   00:09  architect  needs-input  the architect's plan waits for the user's approval
   -> needs-input after 9s
      next: along plan approve add-hello-file
            along daemon run --resume run-1798394685-d413886a
   ```

5. Read the plan in `.along/ISSUES/<type>--<slug>/plan.md`, then type the two commands under `next`.
   The run goes on with the implementation and does not repeat the finished stages.

An issue whose plan is approved beforehand does not pause. `--auto-approve-plan` approves the
architect's plan for this one run without showing it to you.

### Options of `along daemon run`

| Option | Meaning |
| :--- | :--- |
| `<slug>` | Issue to run, as `<slug>` or `<type>--<slug>` |
| `--pipeline <name or path>` | Launch file to run instead of an issue |
| `--issue <slug>`, `--set KEY=VAL` | With `--pipeline`: the issue it works on, and its variables (repeatable) |
| `--resume <run-id>` | Continue a run that is `needs-input`, `interrupted` or `failed` |
| `--runtime <name>`, `--model <id>`, `--timeout <sec>` | For every stage of this run; `--timeout` limits one agent call |
| `--auto-approve-plan` | Issue runs only |
| `--follow` | Show progress until the run ends or pauses; Ctrl+C ends the view, not the run |
| `--json` | Print the run object; with `--follow`, one object per line for each change |

There is no `--effort`: issue runs do not pass it to the agent. A launch file sets it per stage.

The command refuses and queues nothing when the daemon is not running, the issue or run does not
exist, the issue already has an active run, or the runtime is not configured.

## 3. Launch file: prompt, runtime and model in one place

A file in `.along/orchestration/<name>.yaml` says what to run, with which runtime, model and effort:

```yaml
name: hello
vars:
  greeting: Hello from Along
stages:
  - id: make
    agent:
      prompt: "Create HELLO.txt in the repository root with one line: {greeting}"
      runtime: claude-code
      model: sonnet
      effort: high
  - id: check
    run: "grep -q '{greeting}' HELLO.txt"
```

```bash
along daemon run --pipeline hello --set "greeting=Good morning" --follow
```

Agent stages need an `inference:` endpoint. A daemon that works in git worktrees sees committed files
only, so commit the launch file first. All stage fields are listed under
[Universal stages: Pipeline Engine](./topic--multi-runtime-orchestration.md#33-universal-stages-pipeline-engine-along-orchestrate-pipeline).

## 4. Follow a run and see why it stopped

```text
$ along daemon runs
RUN                      TARGET          STATUS       STAGE      TIME  REASON
run-1798394812-ab6d6d58  add-hello-file  failed       scout      1s    scout: claude exited with code 1: Not signed in
run-1798394685-d413886a  other-issue     needs-input  architect  9s    the architect's plan waits for the user's approval
```

- `along daemon runs` lists the newest 20 runs (`--limit <n>`). `along daemon runs <run-id>` shows one run
  with its stages, and with `--follow` it prints the stages as they change.
- `along daemon status` counts active runs and the ones that wait for you.
- `along daemon stop` waits up to 20 seconds for active runs, then ends the workers and agents and
  marks those runs `interrupted`. On Windows it ends them at once. `--resume` continues them after
  the next start.
- When Telegram is set up, a run from the terminal also gets a status card in the first allowed chat.
  Permission requests of an agent are answered on that card. Without Telegram nobody can answer them,
  and each is refused after 120 seconds.
- `TIME` is working time. Waiting in the queue or for your approval is not counted.

The agent's own output is redacted and cut to 200 characters in `REASON`. The full text is in the
transcript under `.along/.session/<slug>/runs/`.

### Run object (`--json`)

| Field | Meaning |
| :--- | :--- |
| `run_id`, `kind`, `target`, `slug` | What runs; `kind` is `issue` or `pipeline` |
| `status` | `queued`, `running`, `needs-input`, `completed`, `failed`, `timeout`, `blocked`, `cancelled`, `interrupted`, `dry-run` |
| `stage`, `runtime`, `model` | Current or last stage and who runs it; `null` when not known |
| `stages` | List of `id`, `status`, `attempt`, `runtime`, `model`, `duration_ms`, `detail` |
| `created_at`, `started_at`, `finished_at`, `elapsed_s` | UTC times, and seconds of work |
| `reason` | Redacted cause of a failure or pause, else `null` |
| `next` | Commands you can type to go on; empty when there are none |
| `worker_alive` | `false` when the record says `running` but its process is gone; `null` when the run is not `running` |
| `worktree_path`, `events_file`, `log_file` | Where to look deeper |

`along daemon runs --json` prints `{"schema": 1, "daemon": {"running": true, "pid": 20596}, "runs": [...]}`.
`along daemon status --json` has `active_runs` and `waiting_runs`.

### Exit codes

| Code | `run` | `run --follow`, `runs <run-id>` |
| :--- | :--- | :--- |
| `0` | Accepted | `completed`, `dry-run`; without `--follow` also `queued` and `running` |
| `1` | Refused | `failed`, `timeout`, `blocked`, `cancelled`, `interrupted`, or the daemon stopped |
| `2` | Usage error | Usage error |
| `3` | - | `needs-input`: the run waits for you |
| `130` | - | You ended the view with Ctrl+C |

`along daemon runs` without a run id exits `0`. `along daemon stop` exits `1` and names the PID when it
could not end a worker or an agent.

## 5. Start a task through the REST API

`along serve` serves the daemon REST API on `http://127.0.0.1:8787`. Its schema is at `/openapi.json` and a
browsable version at `/docs`; both open without a sign-in.

### Endpoints

| Request | What it does |
| :--- | :--- |
| `GET /api/runs` | List runs, newest first. Query: `status`, `limit` (1 to 200) |
| `GET /api/runs/pipelines` | Names of the launch files and built-in pipelines |
| `POST /api/runs` | Submit a run to the daemon |
| `GET /api/runs/{run_id}` | One run with its stages |
| `POST /api/runs/{run_id}/stop` | Cancel a queued run or end a running one |
| `POST /api/runs/{run_id}/resume` | Continue a paused, interrupted or failed run |
| `GET /api/runs/{run_id}/events` | Progress as Server-Sent Events; `Last-Event-ID` continues after that event |

The run in these answers is the daemon's record. Its fields differ from the `--json` object above: the
stage is `current_stage`, and there is no `next`.

### Body of `POST /api/runs`

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `kind` | `issue` or `pipeline` | Default `issue` |
| `slug` | string | Issue to run; for a pipeline, the issue it works on (optional) |
| `pipeline` | string | Launch file name or path; required for `pipeline` |
| `runtime`, `model` | string | For every stage of this run |
| `effort` | string | Pipelines only. Issue runs accept and ignore it |
| `timeout` | integer | Seconds for one agent call |
| `worktree` | boolean | Run in a separate git worktree |
| `dry_run` | boolean | Preview, no agent is started |
| `from_stage` | string | Pipelines: stage to start with |
| `set_vars` | object | Pipeline variables |
| `chat_id` | string | Telegram chat for the status card |

Unknown fields are ignored without an error, so check the spelling. A plan cannot be approved through
REST: use `along plan approve <slug>` on the host.

### Body of `POST /api/runs/{run_id}/resume`

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `answer` | string | Recorded as the answer to every open question of the run |
| `from_stage` | string | Pipelines: stage to continue with |
| `set_vars` | object | Pipeline variables to change |

The body is optional.

### Answers

| Status | Meaning |
| :--- | :--- |
| `200` | The run record |
| `400` | Invalid request, unknown issue or unknown pipeline |
| `401` | Not signed in |
| `403` | Foreign `Origin`, or a missing or wrong `X-CSRF-Token` |
| `404` | Unknown run |
| `409` | The issue already has an active run, or the run cannot be stopped or resumed now |
| `422` | The body does not match the schema, or the runtime is not configured |
| `503` | The server is a viewer (`along dash --web`), not `along serve` |

### Sign-in

The API knows people, not programs: an operator listed in `~/.along/config.yaml` signs in through the
Telegram bot and gets a cookie. There is no API token yet, so a script on the host should use
`along daemon run --json`.

1. `POST /api/auth/challenge` returns `challenge_id` and `manual_command`.
2. Send that command (`/login <nonce>`) to the bot from the operator's account.
3. `GET /api/auth/challenge/{challenge_id}` then sets the session cookie and returns `csrf_token`.
4. Send the cookie with every request, and `X-CSRF-Token` with every `POST`.

### Example with curl

```bash
API=http://127.0.0.1:8787/api
curl -s -X POST $API/auth/challenge                    # note challenge_id, send manual_command to the bot
curl -s -c jar.txt $API/auth/challenge/<challenge_id>  # note csrf_token

curl -s -b jar.txt -H "X-CSRF-Token: <csrf_token>" -H "Content-Type: application/json" \
  -d '{"kind": "issue", "slug": "add-hello-file", "model": "sonnet"}' $API/runs
curl -s -b jar.txt $API/runs/<run_id>
curl -s -N -b jar.txt $API/runs/<run_id>/events
curl -s -b jar.txt -H "X-CSRF-Token: <csrf_token>" -X POST $API/runs/<run_id>/stop
```

## 6. Give the daemon a task from Telegram

`/run <slug>` starts an existing issue and `/task "<title>"` creates one and starts it. `/answer`,
`/resume`, `/stop` and `/status` control runs. The commands and the bot setup are described in
[Telegram control](./topic--vps-service-and-access.md#telegram-control-mvp).
Runs started from the terminal or through REST appear in `/status` as well.
