# Plan: hand a task to the daemon and follow it from the terminal

Execution Mode: Role-Based
Order: 1
Depends on: none
Touches: `scripts/alongkit/daemon_runs.py` (new), `scripts/alongkit/daemon.py`, `scripts/alongkit/commands/daemon.py`, `scripts/alongkit/orchestrator.py`, `tests/test_daemon_runs_cli.py` (new), `tests/test_dashboard_runs_api.py`, `tests/test_daemon_docs.py` (new), `scripts/along_exec.py` (help line), `docs/topic--daemon-tasks.md` (new), `docs/topic--cli-reference.md`, `docs/topic--vps-service-and-access.md`, `docs/topic--autonomous-environment.md`, `docs/topic--multi-runtime-orchestration.md`, `README.md`, `AGENTS.md` (project specifics), `skills/along-team/SKILL.md`, compiled `docs/INDEX.md` and `llms.txt`

## Problem & Root Cause (reproduced on Linux, 2026-12-27, with a stand-in agent)
- No terminal entry: `enqueue_run` (`daemon.py:1282`) is reached only from Telegram and `dashboard/api/runs_api.py`.
  The file queue behind it already works: a `queued` record written into `.along/.daemon/runs/` by another process
  was picked up by a headless daemon and ran to `completed`.
- List: `list_run_records` (`daemon.py:316`) skips `*.checkpoint.json` but not `*.agent.json`. A killed worker leaves
  that file behind, so the 500 survives a daemon restart.
- Lost cause: the scout and architect return `failed` without a reason (`orchestrator.py:413`, `:471`), an exception
  leaves `final_res = {"status": "failed"}` (`:1089`), and no `stage_finished` event is sent for them.
- Unknown issue: `enqueue_run` does not look it up; the claim then fails and is reported as a foreign claim (`:1038`).
- `daemon stop`: `stop_daemon` waits 10 s and then sends SIGKILL (`daemon.py:66`, `:804`), while the daemon gives a run
  20 s (`:70`). Under `along serve`, Uvicorn repeats SIGTERM after its own shutdown, so the process dies before the
  `finally` block that stops the workers (`commands/daemon.py:250`).
- Documentation: `/api/runs` is named in three topics, always inside another subject. The CLI reference describes `along serve` and
  `along daemon` as Telegram ingress plus dashboard, and `along --help` calls the daemon a "Telegram ingress dispatcher".
  README, the docs index and the skills do not mention the API. Of five search questions about it, one led to a page
  that names it as the first result.

## Design / Decisions
- **Two subcommands, no new service**: `run` writes to the existing file queue, `runs` reads it. Both work with the
  headless daemon and with `along serve`, and need only the core package.
- **One submit path**: checks and record building move out of `RunnerDaemon.enqueue_run` into
  `daemon_runs.submit_run(repo_root, ...)`. Telegram, REST and the CLI call it, so their rules cannot drift apart.
  The CLI never writes `daemon.json`: that file belongs to the daemon process.
- **The daemon must be running**: otherwise `run` refuses and queues nothing. A forgotten task that starts days later
  would be worse than an error.
- **`--resume` is included** because an issue without an approved plan always pauses after the architect. Without it the
  terminal flow would end there, or start again and pay for the scout twice.
- **Honest `daemon stop` is in this ticket.** `runs` would otherwise show `running` under a stopped daemon, or hide an agent
  that still edits files. The change is small and touches the same records.
- **`--effort` is not offered**: issue runs drop it today. A pipeline file sets it per stage, and that works.
- **Documentation is part of this ticket**, not a separate one: the page describes the commands made here, and the two would
  otherwise contradict each other between merges.
- **One new page instead of a section in the VPS page**: search ranks titles and headings, and the question is about giving
  a task, not about a VPS. Tried on a copy with a draft page: it came first for all five questions. The other pages link to it
  and do not repeat it.
- **No approval shortcut by default**: `--auto-approve-plan` exists as in Telegram and must be typed for each run.

## Commands

```text
along daemon run <slug> [--runtime <name>] [--model <id>] [--timeout <sec>] [--auto-approve-plan] [--follow] [--json]
along daemon run --pipeline <name|path> [--issue <slug>] [--set KEY=VAL ...] [--runtime ...] [--model ...] [--follow] [--json]
along daemon run --resume <run-id> [--follow] [--json]
along daemon runs [<run-id>] [--limit <n>] [--follow] [--json]
```

A pipeline file in `.along/orchestration/<name>.yaml` is the launch config: it names the prompt, runtime, model and effort.
`runs --follow` needs a run id. `--limit` defaults to 20, newest first.

### Text output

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

$ along daemon runs
RUN                        TARGET          STATUS       STAGE      TIME  REASON
run-1798394812-ab6d6d58    add-hello-file  failed       scout      1s    scout: claude exited with code 1: Not signed in
run-1798394685-d413886a    add-hello-file  needs-input  architect  9s    the architect's plan waits for the user's approval

$ along daemon status
  ...
  Active Runs:         1 (run-1798394900-0c1d2e3f add-hello-file, scout, 42s)
  Waiting for you:     1 (see: along daemon runs)

$ along daemon stop
-> Waiting up to 20s for 1 active run...
-> Daemon (PID 20596) stopped. Interrupted: run-1798394900-0c1d2e3f
   next: along daemon run --resume run-1798394900-0c1d2e3f
```

While a stage has no news, `--follow` prints one `still running` line a minute. Ctrl+C ends the view, not the run.

### JSON
`run --json` and `runs <run-id> --json` print one run object. `runs --json` prints
`{"schema": 1, "daemon": {"running": true, "pid": 20596}, "runs": [...]}`. With `--follow`, one run object per line is printed
for each change. The run object:

| Field | Meaning |
| :--- | :--- |
| `run_id`, `kind`, `target`, `slug` | what runs; `kind` is `issue` or `pipeline` |
| `status` | `queued`, `running`, `needs-input`, `completed`, `failed`, `timeout`, `blocked`, `cancelled`, `interrupted`, `dry-run` |
| `stage`, `runtime`, `model` | current or last stage and who runs it; `null` when not known |
| `stages` | list of `id`, `status`, `attempt`, `runtime`, `model`, `duration_ms`, `detail` |
| `created_at`, `started_at`, `finished_at`, `elapsed_s` | UTC times and seconds |
| `reason` | redacted cause of a failure or pause, else `null` |
| `next` | list of commands for the user, empty when none |
| `worker_alive` | `false` for a `running` record whose process is gone |
| `worktree_path`, `events_file`, `log_file` | where to look deeper |

### Exit codes

| Code | `run` | `run --follow`, `runs <run-id>` with or without `--follow` |
| :--- | :--- | :--- |
| `0` | accepted | `completed`, `dry-run`; without `--follow` also `queued` and `running` |
| `1` | refused: daemon not running, unknown issue or run, issue already active, runtime not configured | `failed`, `timeout`, `blocked`, `cancelled`, `interrupted`, or the daemon died |
| `2` | usage error | usage error |
| `3` | - | `needs-input`, as in `along orchestrate` |
| `130` | - | the view was ended with Ctrl+C |

`along daemon runs` without an id exits 0. `along daemon status` keeps its codes. `along daemon stop` exits 1 and names the PID
when a worker or an agent could not be stopped.

## Steps

### Step 1: Failing tests
**Files**: `tests/test_daemon_runs_cli.py`, `tests/test_dashboard_runs_api.py`
- Agents are replaced by a scripted runtime binary on `PATH` in an isolated home, and by `run:` pipeline stages. No model,
  no network, no Telegram.
- Submit from a separate process to a headless daemon: issue, pipeline file, `--resume` after `along plan approve`.
- Refusals queue nothing: daemon not running, unknown issue, unknown run, issue already active, runtime not configured.
- Two simultaneous submits of one issue: exactly one is accepted.
- Failure cause: agent exit 1 with a message, an exception before the agent starts, a timeout, an exhausted retry limit.
  A secret in the agent's message is redacted. No stage stays `running`.
- List with an `*.agent.json` file present, through the CLI and `GET /api/runs`.
- `--follow`: order of the lines, no replay of old stages after `--resume`, exit codes 0, 1 and 3, valid JSON per line, an end
  when the daemon is killed.
- `daemon stop` during a run, headless and `along serve`: worker and agent are dead, record is `interrupted`, claim released,
  and the run resumes. An idle daemon still stops at once.
- An unrelated live process with a reused PID is never signalled.

**Files**: `tests/test_daemon_docs.py`
- Among documents, the new page is the first `kb-search` result for: "give the daemon a task", "submit a run to the daemon",
  "start a task through the API", "daemon REST API", "POST /api/runs".
- The endpoint list and the body fields in the page equal those of `/api/runs*` in the app's OpenAPI schema, so a changed API
  without a changed page fails.
- The `along daemon` subcommands and options named in the page exist in the parser, and `along daemon --help` names the page.

### Step 2: Records and submit
**Files**: `scripts/alongkit/daemon_runs.py`, `scripts/alongkit/daemon.py`
- `list_run_records` skips `*.agent.json`.
- `submit_run` and `submit_resume` hold `textio.file_lock` on `runs/.submit.lock` around check and write.
- The issue must exist in the main checkout, except for a Telegram task that brings its own file (`seed_issue`).
- `enqueue_run` and `resume_run` call them and keep their signatures, return values and exceptions. REST then answers 400
  for an unknown issue.

### Step 3: Keep the cause
**Files**: `scripts/alongkit/orchestrator.py`
- One helper builds `<role>: <runtime> exited with code N: <message>` from the parsed text, else the runner's
  error, else the last stderr line: one line, 200 characters, through `redact_event_text`.
- Use it for the scout, architect, implementer, timeouts and the exhausted retry limit. An exception stores its message
  before it is raised again.
- Send `stage_finished` with `failed` or `timeout` for the stage that ended the run, and `runtime` and `model` with the scout and
  architect events.
- When the issue file is missing in the worktree, say so and suggest committing it, instead of the claim message.

### Step 4: Commands
**Files**: `scripts/alongkit/commands/daemon.py`, `scripts/alongkit/daemon_runs.py`
- `run_view(repo_root, record)` builds the run object. Text and JSON are both rendered from it.
- `next` for a pause: the open question's `along question answer` command, else `along plan approve`, with `-C <worktree>` for a
  worktree run, then `--resume`.
- `follow_run` reads new events from a byte offset and polls the record twice a second.
- `status` gets the two lines shown above; its JSON gains `active_runs` and `waiting_runs`.

### Step 5: Honest stop
**Files**: `scripts/alongkit/daemon.py`, `scripts/alongkit/commands/daemon.py`
- `stop_daemon` waits for the grace period plus 5 s before SIGKILL when a run is active.
- `run_web_service` installs its own SIGTERM handler that calls `request_stop`, before `server.run()`. Tried on a copy: the
  worker and the agent ended, and the run became `interrupted`.
- After the daemon is gone, `stop_daemon` settles every record still `running`: kill the worker and agent when PID and start
  time match, mark it `interrupted`, release the claim. This also covers Windows, where SIGTERM ends a process at once.

### Step 6: Documentation
**Files**: `docs/topic--daemon-tasks.md` (new, `type: guide`)
- Title "Give the Daemon a Task: Terminal, Launch File, REST API, Telegram". It describes only what works after this ticket.
- **Ways in**, one table with what each needs and does not do:

| Way | Needs | Does not do |
| :--- | :--- | :--- |
| `along daemon run <slug>` | a running daemon | start the daemon |
| `along daemon run --pipeline <file>` | a running daemon, a file in `.along/orchestration/`, an `inference:` endpoint for agent stages | start by itself when the file appears |
| REST `POST /api/runs` | `along serve`, the `dash` packages, an operator signed in through Telegram | serve programs: there is no API token; start under `along daemon start` |
| Telegram `/run`, `/task` | a bot token and an operator id | approve a plan |
| `along orchestrate <slug>` | nothing running | go through the daemon: not listed in `along daemon runs`, ends with the terminal |

- **First run**: runtime, model access (`inference:` or the `oneshot` transport, with a link to the routing rule), start, run, approve,
  resume, stop. Then the launch file with its smallest example.
- **REST reference**: `GET /api/runs` (`status`, `limit` 1 to 200), `GET /api/runs/pipelines`, `POST /api/runs`, `GET /api/runs/{run_id}`,
  `POST .../stop`, `POST .../resume`, `GET .../events` (SSE, `Last-Event-ID`).
  - Body fields of `POST /api/runs` and `/resume` with type and meaning. Stated openly: issue runs ignore `effort`, unknown fields are
    ignored, a plan cannot be approved through REST.
  - Answers: 400 invalid request or unknown issue, 401 not signed in, 403 origin or CSRF token, 404 unknown run, 409 conflict, 422 schema
    or runtime not configured, 503 not under `along serve`.
  - Sign-in as it is today: challenge, `/login <nonce>` in the bot, cookie and `X-CSRF-Token`. Programs should use
    `along daemon run --json` until an API token exists.
  - One worked example with `curl`: sign in, start, read, stop. A pointer to `/docs` and `/openapi.json`.

**Files**: `docs/topic--cli-reference.md`, `docs/topic--vps-service-and-access.md`, `docs/topic--autonomous-environment.md`, `docs/topic--multi-runtime-orchestration.md`
- CLI reference: the two commands, JSON fields, exit codes; `along serve` is described as "daemon, REST API and dashboard".
- The other three get a link where they mention `/api/runs`, Telegram dispatch or pipeline files.

**Files**: `README.md`, `AGENTS.md`, `skills/along-team/SKILL.md`, `scripts/along_exec.py`, `scripts/alongkit/commands/daemon.py`
- README: one sentence and the link in the autonomous mode paragraph.
- `AGENTS.md`, project specifics: one line with the link, because an agent reads it at every session start. The managed protocol block stays as it is.
- `along-team`: how to hand the issue to a running daemon instead. In other repositories the skill and `--help` are all an agent sees, so
  `along daemon --help` lists the ways in and gives the page's GitHub address, and the `daemon` line of `along --help` no longer speaks of Telegram only.
- `docs/INDEX.md` and `llms.txt` are compiled by `along kb-sync`, never edited by hand.

## Overlap with open tickets
- `feat--portable-plan-approval` also edits `orchestrator.py`, in the plan phase. Whichever lands second merges a small conflict.
- `bug--killed-agent-recorded-done`: its race affects a cancelled agent's outcome. Not fixed here.
- `feat--daemon-auto-resume` and `debt--daemon-run-record-retention` can build on `submit_resume` and the cleaned list.

## Verification
- `python .along/scripts/test.py tests/test_daemon_runs_cli.py tests/test_daemon_docs.py -q`, then `tests/test_daemon.py`,
  `tests/test_daemon_subprocess_pool.py`, `tests/test_dashboard_runs_api.py`, `tests/test_orchestrator.py`, then the full suite.
- Manual on Linux: the terminal session from "Text output" on a small repository, with the stand-in agent, then with a real
  Claude Code where it is signed in.
- Documentation: `along kb-sync --strict --strict-sections`, `along budget --check`, and the `curl` example run by hand against a
  local `along serve` as far as the sign-in allows without a bot.
- Windows and Linux: the `python` CI job (`[ci: python]`).

## Out of scope
- A REST token for programs and a skill on top of these commands: the next ticket. The skill would call `along daemon run`,
  and the new page then loses its sentence about programs.
- Role output instructions in the briefs, permission requests over ACP, the choice between an API key and a Claude sign-in.
- Live tool calls, tokens and cost inside a stage, a separate reviewer stage.
- Stopping one run from the terminal. REST and Telegram can do it.

## Revision 2 (2026-12-28T11:37:42Z, along plan revise)

Reason: Departures found while implementing and in the independent review

## Departures found while implementing

- **A pipeline's issue must exist too, on every entry** (REQ-8). The plan spoke of issue runs only. `tests/test_daemon_subprocess_pool.py`
  named two issues without a ticket in its lock test; it now creates them.
- **An issue that lives only in its own worktree is accepted** (made with Telegram `/task`), otherwise it could not be run again.
- **An unknown pipeline file answers 400** through REST. It answered 500, and the new page documents 400.
- **A run submitted from outside takes `dry_run` and the Telegram chat from the daemon that starts it.** Without this a dry-run daemon
  would have worked for real, and an agent's permission request in a terminal run would have been shown nowhere.
- **Record updates between processes**: the daemon wrote its whole copy of a finished run's record several times. A `--resume` typed in
  between was lost. It now merges only the fields it changes.
- **A killed worker's agent is ended**, by the daemon at once and by `along daemon stop` for older leftovers. REQ-9 could not be met otherwise.
- **`along serve` waits 5 s at most for open requests at shutdown**: an open event stream blocked the stop.
- **`TIME` and `elapsed_s` count work only**, not the queue, a pause, or the time after a worker died unseen.
- **`next` after a timeout or used-up retries** is a new run, because a resumed one is refused or stops at once.
- Causes are also stripped of terminal control sequences before they are printed.
- The commands were written before their tests, not after. Each fix was then checked by taking it out: the tests fail without it.
