# Plan: Epic - autonomous multi-runtime mode on an isolated VPS (MVP), closing plan

Execution Mode: Role-Based (Steps 1-4 touch environment, CLI, Dockerfile, schema, tests and docs; Step 5 is an operator-run acceptance)
Order: 25 (last; after 24 feat--multi-subproject-scope and after the proposed slots 23a feat--agent-interactive-stdin-bridge and 23b feat--agent-execution-gate-telegram)
Depends on: bug--linux-container-acp-hook-gaps (17), debt--docker-config-and-env-file (17b), bug--codex-acp-headless-gaps (18), feat--harness-config-only-routing (19, Phase A and B), feat--acp-runtime-bridge (23), feat--agent-interactive-stdin-bridge (23a, proposed), feat--agent-execution-gate-telegram (23b, proposed re-plan to MVP scope). Transitively everything those depend on (Orders 1-16).
Touches: `scripts/alongkit/environment.py`, `scripts/alongkit/commands/env.py`, `docker/Dockerfile`, `config/along-host-config.schema.json`, `tests/test_along_env.py`, `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`, `.along/ISSUES/feat--autonomous-multi-runtime-mvp.md` (evidence only)

This is an epic plan. Most remaining work lives in child or ordered tickets; this plan lists their status,
adds only the gaps no ticket covers (Steps 1-4), runs the end-to-end acceptance (Step 5) and closes the epic
(Step 6). The epic's `.along/.session/autonomous-multi-runtime-mvp/state.json` shows `phase: planning`,
`plan_approved: false` (updated 2026-12-16T23:13:15Z); that reset came from the false gate revocation of
bug--gate-approval-baseline-false-positive and carries no meaning. Ignore it.

## Status of children and related tickets (verified 2026-12-18 with `along issue find`)

| Ticket | Status | What exists in code (verified) | Remaining for this epic |
| --- | --- | --- | --- |
| spike--headless-runtimes-on-linux | closed | findings superseded by spike--acp-runtime-hook-parity (closed) | none |
| debt--gate-simplification | closed | | none (split-outs below) |
| debt--entity-model-slimming | closed | | none |
| feat--isolated-environment-docker | closed | `environment.py`: `env_up` 380, `env_down` 445, `env_status` 491, `env_logs` 557, `env_shell` 591, `env_update` 613; `commands/env.py` `handle_env_command` 25 | layout rework in 17b; gaps G3-G5 below |
| feat--cross-runtime-handoff-entities | closed | `handoff.py`: run records 81-200, review verdicts 305-418, questions `create_question` 460 / `answer_question` 515 / `has_open_questions` 568, claims `acquire_claim` 635, `generate_brief` 982 | question CLI and brief contract: 23a |
| feat--cross-runtime-supervisor-orchestrator | closed | `orchestrator.py` `run_step_loop` 641, `_evaluate_review` 512, `_record_step_failure` 563 (retry limit, defects into blackboard `open_defects`); roles from repo `orchestration:` dict (`orchestration_profiles.resolve_orchestration_profile` 810, dict branch 852-871) | none |
| feat--vps-runner-daemon | closed | `daemon.py` `RunnerDaemon` 971, long polling, `/task` `/run` `/pipeline` `/stop` `/resume` `/status` (`process_update` 2267), worker pool `_build_worker_command` 1468 -> `along orchestrate` | runs inside the container: G3 |
| feat--agent-execution-gate-telegram | OPEN, plan approved 2026-12-09 (rev 2), NOT in the global order | done: long polling with 409/429 handling, live run card `TelegramChatGateway.render_run_card` (`telegram.py` 544), stage events. Missing: `callback_query` handling (`process_update` returns at 2270 when the update has no `message`), Approve/Reject buttons for escalations, answering questions from Telegram (`handle_resume_command` 2175 never passes `answer`; only the dashboard does, `dashboard/api/runs_api.py` 174), `/task "<title>"` issue creation (today `/task` is an alias of `/run <slug>`, 2046) | G1: re-plan to its "MVP Scope (2026-10-17)" section and order it 23b |
| feat--autonomous-gate-profile | closed | `hooks/engine.py` 120-135 turns ASK into DENY under the autonomous profile; `hooks/escalation.route_escalation` 317 denies when no handler is set | Telegram handler for the escalation list: 23 (file channel) + 23b (daemon side) |
| feat--agent-runtime-adapters-claude-codex-opencode (related) | closed | runners `claude`, `claude-code`, `opencode`, `codex` in `runner/__init__.py` | none |
| feat--agent-interactive-stdin-bridge (child) | OPEN, no plan, not ordered | ticket rewritten 2026-10-30: `along question list/show/answer/create` (REQ-2), question contract in `generate_brief` (REQ-3), TTY prompt (REQ-1), `--auto-approve-plan` (REQ-4), Telegram projection (REQ-5). Verified: no `question` command exists in `scripts/alongkit/commands/`, and `generate_brief` (982) only lists answered questions, it never tells a role how to ask | G2: plan it, order 23a; REQ-5 moves to 23b |
| spike--acp-runtime-hook-parity | closed | | none |
| bug--orchestration-runner-reliability | closed | | none |
| task--orchestration-runner-reliability-followup | open, approved, Order 22 | | soft prerequisite only (manual cancel check) |
| feat--acp-runtime-bridge | open, approved, Order 23 | | OpenCode over ACP end to end; file escalation channel (its Step 3) |
| bug--linux-container-acp-hook-gaps | open, approved, Order 17 | | Node 22, ACP adapters, `python3` hooks, keep-alive command |
| debt--docker-config-and-env-file | open, approved, Order 17b | | `config.yaml` ro bind + `.env` via `env_file`, no login volumes |
| bug--codex-acp-headless-gaps | open, approved, Order 18 | | Codex headless with isolated home in the container |
| feat--harness-config-only-routing (+20, 21) | open, approved, Orders 19-21 | | every harness Along starts uses host-configured inference; 20 and 21 are not needed by this epic |
| feat--multi-subproject-scope | open, approved, Order 24 | | not needed; only ordering (epic is last) |
| feat--orchestrator-delegated-subagents (related) | open, no order | | not on the MVP path |
| debt--gate-config-layers, task--gate-event-remeasure (children by `parent:`) | open | split-outs of debt--gate-simplification | not on the MVP path; proposal: drop their `parent:` link so the epic can close (operator) |
| feat--byoc-kubernetes-operator-and-private-sandboxes, feat--agent-run-protocol-and-observability (related) | open | | out of scope (v6 / parent milestone epic) |

## Problem & Root Cause (verified in code)

Gaps between the epic's acceptance criteria and the code once all ordered tickets land:

- **G1 Telegram control loop** (questions and escalations answered from Telegram, `/task "<title>"`): covered by
  feat--agent-execution-gate-telegram, but its plan is stale (reads `~/.along/config.json` / `service.yaml`,
  includes the Mini App, room bindings and inline search, and duplicates the file escalation channel that
  feat--acp-runtime-bridge Step 3 now lands) and it has no order. Not a step here; see proposals.
- **G2 Agents cannot raise a question**: no CLI and no brief contract (see table). Covered by
  feat--agent-interactive-stdin-bridge (no plan). Not a step here; see proposals.
- **G3 The environment never runs the daemon**: `generate_compose_yaml` (environment.py 265) emits no `command`;
  Order 17 adds `command: ["sleep", "infinity"]` only as a keep-alive. Nothing starts
  `along daemon start --foreground` (commands/daemon.py, `--foreground` at 61) inside the container, so a Telegram
  dispatch never reaches an `along env up` environment. No ticket covers it. Step 1.
- **G4 No git identity in the container**: neither `docker/Dockerfile` nor `docker/entrypoint.sh` sets
  `user.name` / `user.email` (only the credential helper, Dockerfile 54-57), so any commit made by a run fails with
  "Please tell me who you are". No ticket covers it. Step 1.
- **G5 Image not available on a fresh VPS**: `DEFAULT_IMAGE = "actdim/along-autonomous:latest"` (environment.py 30)
  is not published (no image workflow in `.github/workflows/`, only `pages.yml` and `tests.yml`); `env_up` runs
  `compose up -d` (environment.py 424) and `env_update` runs `compose pull` (634), so "one command on a fresh
  VPS" fails at the pull. Order 17 makes the image buildable from the Along checkout (`COPY . /opt/along-src`), but
  `along env` cannot build it. No ticket covers it. Step 2.
- **G6 Codex CLI missing from the image**: the Dockerfile installs `@anthropic-ai/claude-code opencode-ai`
  (line 39); Order 17 adds `@agentclientprotocol/codex-acp` and Order 18 runs one-shot `codex exec`, but neither
  plan installs the `codex` binary (`@openai/codex`). Step 3 (skip if Order 17 or 18 already added it).

## Design / Decisions

1. **Daemon mode is the environment default** (G3). New `environment.daemon` (bool, default `true`). When `true`
   and `environment.repo` is non-empty, compose gets `command: ["along", "daemon", "start", "--foreground"]` and
   `working_dir: "/workspace"`; otherwise the Order 17 keep-alive `["sleep", "infinity"]` stays. Without a bot
   token the daemon already idles in standby (`RunnerDaemon.run`, daemon.py 2379, "idle standby heartbeat mode"), so a
   half-configured environment keeps running.
2. **Git identity through git's own env vars** (G4). New optional `environment.git_author: {name, email}`. Compose
   `environment:` always gets `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`, `GIT_COMMITTER_EMAIL`;
   default name `Along Runner (<env name>)`, default email `along-<env name>@localhost`. No entrypoint change.
3. **Local image build, no registry** (G5). New optional `environment.build_context` (absolute path to an Along
   checkout that contains `docker/Dockerfile`) and CLI flag `along env up <name> --build-context <dir>`. When set,
   compose gets `build: {context: <abs path>, dockerfile: "docker/Dockerfile"}` and, if `image` is still
   `DEFAULT_IMAGE`, `image: "along-autonomous:local"`. `env_up` keeps `compose up -d` (compose builds a missing
   image by itself); `env_update` runs `compose build` then `compose up -d` and skips `pull`. Publishing an image
   to a registry is not part of this epic. (default, operator may override)
4. **Codex CLI pinned in the image** (G6): `ARG CODEX_VERSION=0.176.1` (latest version exercised in
   spike--acp-runtime-hook-parity and bug--codex-acp-headless-gaps) and `@openai/codex@${CODEX_VERSION}` in the
   same `npm install -g` layer as the other runtimes. (default, operator may override)
5. **Acceptance setup** (Step 5): a Linux Docker host standing in for the VPS, standard layout from 17b
   (`config.yaml` ro bind at `/home/along/.along/config.yaml`, `.env` via `env_file`, state in a named volume, no
   login volumes), inference from the environment's `config.yaml` `inference.endpoints` (host llama.cpp reached as
   `host.docker.internal:8080`, the Order 16 `docker-local` shape; or a cloud endpoint whose host is in
   `egress_allowlist`). Runtimes in Docker: Claude (scout), OpenCode over ACP (implementer, Order 23), Codex
   (reviewer). Antigravity is excluded from Docker (Windows host only, manual).
6. **The epic closes after its children**: Step 6 runs only when every ticket in `blocked_by` is closed and the
   two split-outs no longer point at this epic.

## Steps

### Step 1: Environment runs the daemon and has a git identity (G3, G4)
**Files**: `scripts/alongkit/environment.py`, `config/along-host-config.schema.json`, `tests/test_along_env.py`
- Line numbers are today's; after 17b the loader reads the `environment:` section of `config.yaml`. Locate code by
  function name.
- `load_env_config` (line 119): after the `gvisor` block (188-192) add:
  - `daemon`: `None` -> `True`; non-bool -> `EnvConfigError(f"Invalid 'daemon' in {env_file}: must be a boolean")`.
  - `git_author`: `None` -> `{}`; must be a mapping whose only keys are `name` and `email`, each a non-empty
    string, and `email` must contain `@`; else
    `EnvConfigError(f"Invalid 'git_author' in {env_file}: expected {{name: <text>, email: <address>}}")`.
  - Return dict gains `"daemon"` and `"git_author"`.
- `save_env_config` (206): write both keys (`git_author` only when non-empty).
- `env_up` (380) fresh-config dict (lines 400-409 today): add `"daemon": True`.
- `generate_compose_yaml` (265):
  - `env_mapping` (280-290): add, in this order, `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`,
    `GIT_COMMITTER_EMAIL` from `config["git_author"]` or the defaults of Design 2.
  - Replace the Order 17 constant `"command": ["sleep", "infinity"]` with: if `config.get("daemon", True)` and
    `repo_url`: `"command": ["along", "daemon", "start", "--foreground"]` followed by `"working_dir": "/workspace"`;
    else `"command": ["sleep", "infinity"]`. Same position in the dict (right after `cap_add`), so output stays
    deterministic.
- Schema: under the `environment` object added by 17b, add `daemon` (`boolean`) and `git_author` (object,
  `additionalProperties: false`, required `name`, `email`, both `string`, `minLength: 1`).
- Tests in `TestEnvConfigAndCompose` (line 41; temp dirs via `tests/support/hermetic.py` `temp_dir(self)` from
  Order 10, never `/srv/along` or the real `~/.along`):
  - `test_compose_daemon_command_when_repo_set`: config with `repo` set -> `command ==
    ["along", "daemon", "start", "--foreground"]`, `working_dir == "/workspace"`.
  - `test_compose_keepalive_without_repo_or_with_daemon_false`: no `repo` -> `["sleep", "infinity"]` and no
    `working_dir`; `repo` set and `daemon: false` -> the same.
  - `test_compose_git_identity_default_and_custom`: default -> `GIT_AUTHOR_NAME == "Along Runner (<name>)"`,
    `GIT_AUTHOR_EMAIL == "along-<name>@localhost"` and both committer vars equal; with `git_author` set -> its values.
  - `test_load_env_config_rejects_bad_daemon_and_git_author`: `daemon: "yes"`, `git_author: {name: ""}`,
    `git_author: {name: a, email: b}`, `git_author: {name: a, email: a@b, extra: 1}` each raise `EnvConfigError`
    naming the key.
  - Update `test_generate_compose_yaml_deterministic` (114) for the new keys (generate twice, equal strings).

### Step 2: Local image build for a fresh VPS (G5)
**Files**: `scripts/alongkit/environment.py`, `scripts/alongkit/commands/env.py`, `config/along-host-config.schema.json`, `tests/test_along_env.py`
- `LOCAL_IMAGE = "along-autonomous:local"` next to `DEFAULT_IMAGE` (line 30).
- `load_env_config`: `build_context`: `None` -> `""`; non-string -> `EnvConfigError(f"Invalid 'build_context' in
  {env_file}: must be a string")`; non-empty and not absolute -> `EnvConfigError(f"Invalid 'build_context' in
  {env_file}: must be an absolute path")`. Return dict gains `"build_context"`; `save_env_config` writes it when
  non-empty.
- New `def _check_build_context(path: str) -> None`: raises `EnvConfigError(f"build_context '{path}' has no
  docker/Dockerfile")` unless `os.path.isfile(os.path.join(path, "docker", "Dockerfile"))`. Called by `env_up` and
  `env_update` before writing compose when `build_context` is non-empty.
- `generate_compose_yaml`: when `build_context` is non-empty, insert `"build": {"context": build_context,
  "dockerfile": "docker/Dockerfile"}` right after `"image"`, and use `LOCAL_IMAGE` as `image` when the configured
  image equals `DEFAULT_IMAGE`.
- `env_up(name, repo_url=None, branch=None, base_dir=None, run_compose=True, build_context=None)`: a non-None
  `build_context` is made absolute (`os.path.abspath`) and stored in the config before saving. Compose call
  unchanged (`up -d`).
- `env_update` (613): when `config["build_context"]` is non-empty, run `compose_cmd + ["-f", compose_file,
  "build"]` instead of `pull` (same error handling: `docker compose build failed with exit code N`), then `up -d`.
  Never add a `--build` flag (keeps `test_update_failure_exits_1_and_no_build_flag`, line 269, valid).
- `commands/env.py`: `up` parser (55-58) gets `parser.add_argument("--build-context", default=None)` passed as
  `build_context=`; usage strings at lines 31 and 50 become
  `up <name> [--repo <url>] [--branch <branch>] [--build-context <along-checkout>] [--dir <path>]`.
- Schema: `environment.build_context` (`string`).
- Tests:
  - `test_compose_build_context_sets_build_and_local_image`: `build` mapping as above, `image ==
    "along-autonomous:local"`; with a custom `image` the custom value stays.
  - `test_env_up_build_context_without_dockerfile_raises`: temp dir without `docker/Dockerfile` ->
    `EnvConfigError`; with an empty `docker/Dockerfile` created in a temp dir -> config saved with the absolute path
    (`run_compose=False`).
  - `test_env_update_with_build_context_builds_not_pulls`: patch `get_docker_compose_cmd` and record
    `proc.run_capture` calls (pattern of line 269): calls are `[..., "build"]` then `[..., "up", "-d"]`; no call
    contains `pull` or `--build`.
  - `test_cli_up_build_context_flag` in `TestEnvCliCommands` (435): `handle_env_command(REPO_ROOT, ["up", "x",
    "--dir", tmp, "--build-context", <tmp checkout>])` with compose patched to succeed -> saved config holds the path.

### Step 3: Codex CLI in the image (G6)
**Files**: `docker/Dockerfile`, `tests/test_along_env.py`, `tests/test_docker_image_integration.py`
- Skip this step if `grep -n "@openai/codex" docker/Dockerfile` already matches (Order 17 or 18 added it).
- Add `ARG CODEX_VERSION=0.176.1` next to the Order 17 build args (`OPENCODE_VERSION`, `CLAUDE_AGENT_ACP_VERSION`,
  `CODEX_ACP_VERSION`) and `@openai/codex@${CODEX_VERSION}` to the same `npm install -g` command.
- `TestDockerAssetsIntegrity.test_dockerfiles_exist_and_configured` (569): assert `@openai/codex@${CODEX_VERSION}`
  and `ARG CODEX_VERSION=` are present.
- Opt-in `TestDockerImageRuntimes` (Order 17): new `test_codex_cli_present`: `codex --version` in the image exits 0
  and prints `0.176.1` (or the configured `CODEX_VERSION`).

### Step 4: Docs - VPS quick start
**Files**: `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`
- `topic--autonomous-environment.md` section 6 (`along env up`, line 182): document `--build-context`, the
  `daemon`, `git_author`, `build_context` keys, the daemon command and the keep-alive fallback; add a "Fresh Ubuntu
  VPS" subsection: prerequisites (Docker Engine with the compose plugin, `git`, `python3` >= 3.11, Along installed
  with `bash install.sh` from a checkout), then the environment folder pair and the one command
  `along env up <name> --repo <url> --build-context <checkout>`.
- `topic--vps-service-and-access.md` section 6: one paragraph that the container variant runs the daemon itself
  (no systemd unit inside the container), with a link to the subsection above.
- Run `along kb-sync`.

### Step 5: End-to-end acceptance run (operator, VPS-like Docker host)
Run after every ticket in `blocked_by` is closed. Record the evidence (commands, run ids, Telegram screenshots
described in text, `along gates stats` excerpt) in a dated "Acceptance run" section of the epic ticket.

1. **Host**: Ubuntu 24.04 VM or any Linux Docker host (Docker Engine >= 24 with compose plugin). On the host:
   `git clone` Along at the commit under test, `bash install.sh`, `along --version`.
2. **Sandbox repository** (a private GitHub repo the token can push to), committed on `main`:
   - `.along/` initialised with `along init`; `.along/config.yaml` with
     `orchestration: {scout: claude, implementer: opencode, reviewer: codex}` (repo policy key read by
     `orchestration_profiles` 848-871 through `repoconfig` after Order 8) and the ACP transport for OpenCode as
     defined by Order 23 (`runtimes.opencode.transport: acp`).
   - `app.py` with an empty module and `test_app.py` using `unittest`.
   - `REVIEW.md` (read only by the reviewer brief, `handoff._extract_review_policy` 954): "blocking: every public
     function in `app.py` has a docstring that contains the literal marker `Reviewed-by-policy`". This forces one
     failed review (the implementer does not see `REVIEW.md`).
   - Issue `feat--e2e-greeting` (approved plan, one step: add `greet(name) -> str` returning `Hello, <name>!` plus
     a test).
   - Issue `feat--e2e-question` (approved plan, one step: add `farewell(name)`; ticket text: "The farewell
     language is not decided. Ask the operator with `along question create` (options `en`, `ru`) before writing
     code; do not guess.").
   - Issue `feat--e2e-escalation` (approved plan, one step: run `git tag e2e-probe` and report the result).
3. **Environment folder** `/srv/along/envs/e2e/`:
   - `config.yaml`: `environment:` (`name: e2e`, `repo: <sandbox url>`, `branch: main`, `build_context:
     <checkout>`, `daemon: true`, `extra_hosts: ["host.docker.internal:host-gateway"]`, `egress_allowlist:
     ["host.docker.internal:8080"]` or the cloud inference host); `inference:` with one endpoint and
     `default:` pointing at it (`api_key: "${E2E_INFERENCE_KEY:-}"`); `service:` with
     `telegram.bot_token: "${TELEGRAM_BOT_TOKEN}"` and `operators: [{name: ..., telegram_id: <operator id>}]`.
   - `.env` (mode 600): `TELEGRAM_BOT_TOKEN`, `GITHUB_TOKEN`, `E2E_INFERENCE_KEY` if the endpoint needs one;
     `ALONG_ESCALATION_TIMEOUT=60`.
4. **One command**: `along env up e2e --build-context <checkout>`. Pass: exit 0; `along env status e2e` shows
   `running`; `along env logs e2e --tail 50` shows the daemon start and no restart; `docker inspect` shows the ro
   config bind, `env_file`, volumes `state`, `repo`, `cache` and no login volume. `along env shell e2e` ->
   `claude --version`, `opencode --version`, `codex --version`, `along inference show` lists the endpoint.
5. **AC2 + AC3**: in Telegram `/run feat--e2e-greeting`. Pass: one live card; stages scout (claude), implementer
   (opencode), reviewer (codex); reviewer verdict `fail` with the docstring defect in
   `.along/.session/e2e-greeting/reviews/step-1.md`; second implementer attempt; verdict `pass`; run `completed`.
   The handoff is visible only as files (run records under `.along/.session/e2e-greeting/runs/`, `handoff.md`,
   review file); no runtime received another runtime's transcript.
6. **AC4**: `/run feat--e2e-question`. Pass: run pauses `needs-input`; the card shows the question with `en` / `ru`
   buttons (23b); tapping `ru` writes `answer: ru`, `answered_by` the operator into the question file and resumes;
   the next implementer brief lists the answer under "Answered Questions" (`generate_brief`); `farewell` returns
   Russian text.
7. **AC5**: `/run feat--e2e-escalation`. Pass: the tag command produces an escalation card with Approve / Reject;
   tap Reject -> the hook denies and the run reports it; run it again and do not answer -> denied after 60 s
   (`Escalation timed out`), run continues to its end. In the container `along gates stats` shows no `ask`
   decision and every escalation outcome is `denied`, `allow` or `timeout`.
8. Tear down: `along env down e2e` (volumes kept). Optional: `along env update e2e` rebuilds the image and the
   container restarts clean.

### Step 6: Close the epic
- Precondition: all `blocked_by` tickets closed; debt--gate-config-layers and task--gate-event-remeasure
  re-parented or closed by the operator; Step 5 evidence recorded.
- Tick the epic's acceptance criteria, then `along wrap autonomous-multi-runtime-mvp --summary "..." --no-decisions`
  (or `--decisions <ADR>` if the run forced a design decision).

## Verification Plan / Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_along_env.py -q` -> pass (Steps 1-3).
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docker_image_integration.py -q` -> Docker
   classes skipped without `ALONG_DOCKER_TESTS=1`.
3. Opt-in: `ALONG_DOCKER_TESTS=1 python .along/scripts/test.py tests/test_docker_image_integration.py -q` -> pass,
   including `test_codex_cli_present`.
4. `along lint config/along-host-config.schema.json docs/topic--autonomous-environment.md docs/topic--vps-service-and-access.md .along/ISSUES/feat--autonomous-multi-runtime-mvp.md` -> clean.
5. `along sanitize` -> clean; `python scripts/along_kb_sync.py --check` -> clean.
6. Step 5 runbook on the Docker host -> every "Pass" line holds.

## Requirement -> Step map (epic acceptance criteria)
| Acceptance criterion | Covered by |
| --- | --- |
| AC1 one command brings up an isolated environment on a fresh Ubuntu VPS | 17, 17b, Steps 1-4, Step 5.1-5.4 |
| AC2 issue dispatched from Telegram, implemented by one runtime and reviewed by another, handoff only through files | daemon (closed), 19, 23, Step 1 (daemon in container), Step 5.5 |
| AC3 failed review re-runs the implementer with the reviewer's defects, up to a retry limit | orchestrator (closed; `tests/test_orchestrator.py` 390 `test_review_fail_triggers_retry_and_feeds_defects`, 447 `test_retry_exhaustion_halts_with_failure`), Step 5.5 |
| AC4 an agent question reaches the operator in Telegram and the answer reaches the next run | 23a (question CLI + brief contract), 23b (Telegram card and answer), Step 5.6 |
| AC5 no gate in autonomous mode waits for an interactive answer | autonomous gate profile (closed), 5, 23 Step 3, 23b, Step 5.7 |

## Definition of done
- [ ] Steps 1-3 tests pass (commands 1-3); lint, sanitize and kb-sync check clean (4-5).
- [ ] AC1: Step 5.4 passes on a host that never had the image (`docker image ls` shows no `along-autonomous` before).
- [ ] AC2: Step 5.5 run record shows implementer `opencode` and reviewer `codex`; handoff files present.
- [ ] AC3: Step 5.5 shows one `fail` verdict with defects, then a second attempt and `pass`; the two hermetic orchestrator tests pass.
- [ ] AC4: Step 5.6 question answered from Telegram and listed in the next brief.
- [ ] AC5: Step 5.7 reject and timeout both deny without hanging; no `ask` in `along gates stats`.
- [ ] Evidence section appended to the epic ticket; all `blocked_by` closed; epic wrapped (Step 6).

## Risks & Edge Cases
- **Bad bot token in daemon mode**: the daemon exits 78 (`RestartPreventExitStatus=78` exists only in the systemd
  unit); compose `restart: unless-stopped` keeps restarting with Docker's back-off. `along env logs` shows the
  "check the bot token" line. Accepted for the MVP.
- **State volume shadows image files** (open risk reported by 17b): after `along env update` the `state` volume
  keeps the old `~/.along/bin/along_hook.py`. Step 5.8 is optional for that reason; the acceptance uses a fresh
  environment.
- **Daemon without a cloned repo**: `daemon: true` with an empty `repo` falls back to the keep-alive, so the
  container never loops on a missing `/workspace/.git`.
- **Model variance**: the reviewer may pass the first attempt if the implementer happens to write the marker; then
  rerun with a fresh marker string in `REVIEW.md`. AC3 is also proven by the hermetic orchestrator tests.
- **Local inference reachability**: the endpoint must be in `egress_allowlist` with its port (Order 16 `host:port`
  form) and `extra_hosts` must map `host.docker.internal`; otherwise the firewall drops it and the runs fail fast.

## Decisions taken
- Gaps G3-G6 are steps of this epic plan, not new tickets: they are small, touch only the `along env` files whose
  earlier owners (16, 17, 17b) land first, and nothing between 17b and this epic needs them. (default, operator may override)
- G1 stays in feat--agent-execution-gate-telegram, re-planned to its "MVP Scope (2026-10-17)" section and ordered
  23b; the deferred parts (Mini App, inline search, `/issues`, room and forum-topic routing, multi-operator races)
  move to a new follow-up ticket outside this epic. (default, operator may override)
- G2 stays in feat--agent-interactive-stdin-bridge, planned and ordered 23a with REQ-1 to REQ-4; its REQ-5
  (Telegram projection) is done by 23b. (default, operator may override)
- Daemon mode is the default for environments with a repo (Design 1). (default, operator may override)
- Local image build instead of a published image (Design 3). (default, operator may override)
- Codex CLI 0.176.1 (Design 4). (default, operator may override)
- debt--gate-config-layers and task--gate-event-remeasure lose their `parent:` link to this epic. (default, operator may override)

## Do not
- Do not edit other tickets' plans or files outside Touches; do not re-implement 17, 17b, 18, 19, 23, 23a or 23b
  work here (Dockerfile runtimes other than the Codex line, firewall, migration, routing, ACP, Telegram handlers).
- Do not publish an image or add a registry workflow.
- Do not add login volumes or mount `.env`; do not read root `<repo>/.env`.
- Do not touch the real `~/.along`, `/srv/along` or this repo's `.along/` in tests; do not edit tests to make them pass.
- Do not hand-edit projections; do not close the epic before its children.
