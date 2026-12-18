# Plan: ACP runtime bridge and unified run event model (revision 2, post-spike)

Execution Mode: Role-Based
Order: 23
Depends on: `debt--unified-repo-config-yaml` (8, the only repo config reader), `feat--repo-test-along-home` (16, config for opt-in probe recordings), `bug--linux-container-acp-hook-gaps` (17) and `bug--codex-acp-headless-gaps` (18) (decide which runtimes may default to ACP on Linux and for Codex), `feat--harness-config-only-routing` (19, the single inference launch resolver the bridge calls). Soft: `task--orchestration-runner-reliability-followup` (22, manual cancel baseline).
Touches: `scripts/alongkit/acp/__init__.py` (new), `scripts/alongkit/acp/events.py` (new), `scripts/alongkit/acp/client.py` (new), `scripts/alongkit/acp/models.py` (new), `scripts/alongkit/runner/acp_runner.py` (new), `scripts/alongkit/runner/registry.py` (new), `scripts/alongkit/runner/__init__.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/orchestration_profiles.py`, `scripts/alongkit/service_config.py`, `scripts/alongkit/commands/config.py`, `scripts/alongkit/commands/orchestrator.py`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/daemon.py`, `scripts/alongkit/handoff.py`, `scripts/alongkit/session.py`, `scripts/alongkit/hooks/escalation.py`, `scripts/along_hook.py`, `dashboard/api/runs_api.py`, `pyproject.toml`, `docs/topic--agent-run-protocol.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`, tests listed per step

## What changed in revision 2 (2026-12-17)
- Rollout order and per-runtime conditions now follow the closed `spike--acp-runtime-hook-parity` verdict:
  opencode, then claude (`claude-agent-acp`), then agy, then codex. The ticket title "Antigravity first" is
  stale: `agy acp` works only on Windows with the maintainer's subscription login (the one exception to
  "no per-harness login") and is BLOCKED on headless Linux (`-32000 Authentication required`). The end-to-end
  smoke run moves from `agy` to `opencode` on host-configured local inference; `agy` stays a Windows manual check.
- `blocked_by` was `[spike--acp-runtime-hook-parity, bug--orchestration-runner-reliability]`, both done. It is
  replaced with the real prerequisites from the global order (header above).
- Config follows the settled model: no new reader of `.along/config.json`; repo policy keys through
  `repoconfig.load_repo_config()`; inference and secrets only from the host config (`~/.along/config.yaml`,
  `~/.along/.env`) with Compose `${VAR}` references and plain keys (`api_key: "${X}"`, no `*_env`, no `${env:...}`).
- Corrected stale paths: run records and stream events live in `.along/.daemon/runs/<run_id>.{json,events.jsonl,
  checkpoint.json,agent.json}` (`daemon.get_run_record_path` / `get_run_events_path` / `get_run_agent_path`,
  `scripts/alongkit/daemon.py` ~139-156), not under `.along/.session/<slug>/runs/`. Only the transcript is per
  session: `handoff.get_transcript_path` -> `.along/.session/<slug>/runs/<run_id>.transcript.log`
  (`scripts/alongkit/handoff.py` ~202).
- Conformance replays use the fixtures the spike already recorded (`tests/fixtures/acp/{opencode,claude,agy,codex,
  codex-local}/*.ndjson` with `*.summary.json`); new recordings use `tests/conformance/acp_probe.py` with
  `ALONG_HOME` pointing at a temp copy of `tests/along-home/` (`feat--repo-test-along-home`), never the real `~/.along`.
- A fifth duplicated runtime list was found: `inference.RUNTIME_API_MAP` / `RUNTIME_ALIASES`
  (`scripts/alongkit/inference.py` ~47, ~339). The registry references it instead of copying it; `inference.py`
  itself is owned by `feat--harness-config-only-routing` (Order 19).

## Problem & Root Cause (verified in code, 2026-12-17)
- Runtimes are one-shot CLI processes parsed after exit (`scripts/alongkit/runner/*.py`, `BaseRunner.execute_run`),
  so there is no live per-item event model, no session resume and permissions are bypassed by flags.
- Runtime lists are duplicated in five places: `runner/__init__.py:25` `RUNNER_MAP` (no `antigravity`/`agy`),
  `orchestrator.py:46` `ORCHESTRATOR_RUNTIMES`, `orchestration_profiles.py:37` `VALID_RUNTIMES` (both without
  `antigravity`/`agy`), `service_config.py:626` `_get_runner_class()` (maps `antigravity`/`agy` to the IDE launcher
  `AntigravityRunner`), `inference.py:47` `RUNTIME_API_MAP`. `commands/config.py:245` validates against
  `ORCHESTRATOR_RUNTIMES`, `commands/orchestrator.py:40` against `VALID_RUNTIMES`, `commands/ops.py:204` builds its
  own list from `RUNNER_MAP`.
- Stage events are `schema: 1` dicts with key `event` (`orchestrator.py` ~209-240 `CrossRuntimeOrchestrator._emit_event`,
  ~1223-1250 `PipelineOrchestrator._emit_event`), folded by `daemon._fold_events` (~355) and read by
  `dashboard/api/runs_api.py` (~219). There is no `seq`.
- `hooks/escalation.py` has only the in-memory `set_escalation_handler()` (~58); no file channel yet
  (`feat--agent-execution-gate-telegram` is open, plan approved, not in the global order).
- `pyproject.toml` core `dependencies` is only `ruamel.yaml>=0.18`; the `agent-client-protocol` package pulls
  `pydantic`, so it cannot be a core dependency (`ADR-2026-10-29--along-core-and-dash-extra`).

## Design / Decisions
1. **Stdlib transport, optional SDK.** `scripts/alongkit/acp/client.py` implements stdio JSON-RPC 2.0 (framing,
   requests, notifications, agent-to-client requests) with `subprocess`, `threading`, `queue`, hardened from
   `tests/conformance/acp_probe.py` (`AcpClient` ~342-475, `kill_tree` ~321, `_child_env` ~309,
   `ProbeRedactor` with `RE_EMAIL` ~104-175, `compact_chunks` ~191). An `acp` extra
   (`agent-client-protocol`) in `pyproject.toml` is used only by `acp/models.py` to validate payloads when
   installed; the core path never imports it.
2. **Run event schema 2** (`acp/events.py`): envelope `{schema: 2, seq, ts, run_id, session_key, slug, stage_id,
   role, runtime, kind, turn_id, item_id, data}` with `seq` 1..N per run. Kinds: `run.started`, `stage.started`,
   `stage.completed`, `stage.failed`, `stage.retrying`, `run.needs_input`, `run.finished`, `session.initialized`
   (capabilities, modes, agent version), `turn.started`, `turn.completed` (`stop_reason`), `turn.cancelled`,
   `message.delta`/`message.completed`, `thought.delta`/`thought.completed`, `tool_call.started`/`updated`/`completed`,
   `plan.updated`, `file_change`, `permission.requested`/`resolved`, `question.opened`, `usage.updated`, `error`.
   Readers (`daemon._fold_events`, `runs_api`) accept `schema: 1` and `schema: 2`. Stream file stays
   `daemon.get_run_events_path()`; persisted transcript is `<run_id>.transcript.ndjson` next to the existing
   `.transcript.log` from `handoff.get_transcript_path()`.
3. **Escalation channel** (REQ-4): if `feat--agent-execution-gate-telegram` has not landed when this starts, Step 3
   lands only its transport-independent file channel in `hooks/escalation.py`, with the exact Revision 2 record
   of that plan (`{schema: 1, req_id, run_id, issue_slug, source: "hook" | "acp", kind: "tool" | "question" | "plan",
   op_type, tool_name, redacted_detail, redacted_command, options, created_at, expires_at}` and decision
   `{schema: 1, req_id, decision, option_id, user_id, username, decided_at}`), directory
   `ALONG_ESCALATION_DIR=<repo>/.along/.daemon/escalations/<run_id>`, env keys `ALONG_ESCALATION_DIR`,
   `ALONG_ESCALATION_TIMEOUT`, `ALONG_DAEMON_RUN_ID`. Fail closed on timeout (`reject_once` in ACP, DENY in hooks);
   `allow_always` is never chosen automatically; withdrawn on `session/cancel`.
4. **One runtime registry** (`runner/registry.py`, REQ-8): `RuntimeSpec(canonical_name, aliases, default_transport,
   acp_command, acp_pinned_package, hook_runtime, oneshot_runner_cls, preflight_binary, role_modes, inference_api,
   min_versions)`. `inference_api` is read from `inference.RUNTIME_API_MAP` (not copied). The IDE launcher
   `runner/antigravity.py` (`along run antigravity`) stays separate from the headless `agy acp` spec.
5. **Rollout per the spike verdict** (REQ-6), as registry defaults:

   | Order | Runtime | Default transport | Conditions |
   | :--- | :--- | :--- | :--- |
   | 1 | `opencode` (`opencode acp`) | acp | `opencode >= 2.3.2` for the V2 `along-gates.js` plugin, checked in preflight (older fails open: fall back to oneshot with a warning). Stop denials arrive as JSON-RPC `-32603` on `session/prompt`: normalized (Design 7). |
   | 2 | `claude` (`npx -y @agentclientprotocol/claude-agent-acp@0.117.1`) | acp | Hooks need `python3` resolution on POSIX (fixed by Order 17); preflight refuses ACP on POSIX when the installed hook command cannot run. |
   | 3 | `antigravity`/`agy` (`agy acp`) | acp on Windows only | Subscription login (the documented exception); on Linux preflight reports BLOCKED and the runtime is not selectable. No local-model path. |
   | 4 | `codex` (`npx -y @agentclientprotocol/codex-acp@2.14.0`) | decided by Order 18 | ACP only where hooks are trusted (pre-trusted host `~/.codex/hooks.json`, or the trust mechanism Order 18 lands); otherwise oneshot. Contract from Order 18: the registry reads `runtime_home.CODEX_ACP_HOOKS_TRUSTED` (False until upstream codex-acp trusts user hooks) to pick the transport, and every Codex ACP session sets its mode from `runtime_home.codex_sandbox_mode()`; the ACP `agent` mode is never used. Local endpoints use mode `workspace-write` (Guardian Review HTTP 400 in `agent` mode). Node `>= 22.15` checked in preflight. |
   | n/a | `pi`, `deepseek`/`dsh`, `generic` | oneshot | `pi 1.8.0` has no ACP; routing via `feat--harness-config-only-routing`. |

   Oneshot stays selectable per runtime (`--transport oneshot`, role/stage `transport: oneshot`, repo
   `runtimes.<name>.transport`) until that runtime passes its conformance replay.
6. **Config (settled model).** Repo policy: `runtimes.<name>.transport` and role/stage `transport` in
   `.along/config.yaml`, read only through `repoconfig.load_repo_config()` (Order 8) and the orchestration
   profile loader; no new key in `.along/config.json`. Inference: the bridge asks the Order 19 resolver (built on
   `inference.runtime_launch`, `scripts/alongkit/inference.py` ~345) for the child env of the selected host
   endpoint; keys come from `inference.endpoints.<name>.api_key: "${VAR}"` in `~/.along/config.yaml` with values in
   `~/.along/.env`. Run-scoped adapter files (the Codex `CODEX_HOME/config.toml`, as in
   `acp_probe._codex_acp_config_toml` ~580) hold no secret values: the key is passed by env only, and the temp dir
   is removed after the run.
7. **Correlation and Stop normalization** (REQ-5). Before launch the child env gets `ALONG_ISSUE_SLUG`,
   `ALONG_DAEMON_RUN_ID`, `ALONG_ESCALATION_DIR`; host agent vars are scrubbed (`_HOST_AGENT_VARS` /
   `_HOST_AGENT_VAR_PREFIXES`, probe ~268-307). Right after `session/new` / `session/resume` the bridge writes the
   binding `<hook_runtime>--<acp_session_id>` (as `acp_probe.bind_probe_session` ~561 does) so native hook ledger
   events join the run. On `-32603` from `session/prompt` with a Stop denial newer than the turn start in the
   session ledger, the bridge sends one corrective continuation prompt (bounded to 1, like `stop_hook_active`),
   then records `stage.failed` with the gate reason instead of an RPC crash.

## Steps

### Step 1: Run event schema 2, assembler and dual-schema readers (REQ-1, REQ-3)
**Files**: `scripts/alongkit/acp/__init__.py`, `scripts/alongkit/acp/events.py`, `scripts/alongkit/orchestrator.py`,
`scripts/alongkit/daemon.py`, `dashboard/api/runs_api.py`, `scripts/alongkit/session.py`, `tests/test_run_event_schema.py` (new)
- `RunEvent`, `RunEventAssembler` (monotonic `seq`, append under `textio.file_lock`, optional listener for the
  daemon live push, text-delta coalescing for the persisted transcript, `telemetry.redactor.Redactor` plus e-mail
  scrubbing), `validate_run_event()`.
- Both `_emit_event` methods in `orchestrator.py` emit through the assembler (schema 2, same `run_id`);
  `daemon._fold_events` and `runs_api` read schema 1 and 2.
- `session.unrecorded_files()` (~1938-1993) accepts `runs/*.transcript.log` and `runs/*.transcript.ndjson`, so
  `along wrap` does not stop on persisted transcripts (test for both suffixes).

### Step 2: ACP client, `AcpRunner`, handshake, modes, resume (REQ-2, REQ-3, REQ-5)
**Files**: `scripts/alongkit/acp/client.py`, `scripts/alongkit/acp/models.py`, `scripts/alongkit/runner/acp_runner.py`,
`scripts/alongkit/handoff.py`, `pyproject.toml`, `tests/test_acp_client.py` (new)
- `AcpStdioClient` and `AcpRunner(BaseRunner)`: env from `BaseRunner.ENV_ALLOW` (`runner/base.py` ~127) plus the
  Order 19 launch env, host-agent scrub, `<run_id>.agent.json` sidecar and `proc.kill_process_tree`
  (`proc.py` ~453) on cancel, timeout and `BaseException`; handshake timeout separate from turn timeout (`npx`
  cold start).
- `initialize` -> `run_record["acp_capabilities"]` (agent info, capabilities, modes, auth methods; e-mail redacted).
- `session/new` with `cwd`, MCP servers, the Along role brief (via `_meta` system prompt append where advertised,
  else the first prompt turn); `session/set_mode` from `RuntimeSpec.role_modes` (non-bypass modes only: `plan` /
  `read-only` for scout and reviewer, `acceptEdits` / `accept-edits` / `auto` / `workspace-write` for implementer).
- Resume: when the run record has `acp_session_id` and the agent advertises `loadSession` / `resume`, call
  `session/resume` (or `session/load`), else `session/new` with the brief.
- Transcript `<run_id>.transcript.ndjson` (redacted, compacted) plus the existing `.transcript.log` summary.

### Step 3: File escalation channel for permissions and questions (REQ-4)
**Files**: `scripts/alongkit/hooks/escalation.py`, `scripts/along_hook.py`, `scripts/alongkit/acp/client.py`,
`scripts/alongkit/runner/base.py` (`ENV_ALLOW` gets the three escalation keys), `tests/test_acp_escalation.py` (new)
- Skip the escalation.py part if `feat--agent-execution-gate-telegram` has already landed it; otherwise add
  `FileEscalationHandler`, `write_escalation_request()`, `await_escalation_decision()` per Design 3, wired in
  `along_hook.py` when `ALONG_ESCALATION_DIR` is set.
- `session/request_permission` -> request with `source: "acp"`, `kind: "tool"`; approve -> `allow_once` (or the
  chosen `option_id`), reject or timeout -> `reject_once`; on cancel the request is marked withdrawn.
- Agent questions -> `.along/.session/<slug>/questions/<id>.md` (already allowed by `unrecorded_files`) plus a
  `kind: "question"` request; the run moves to `needs-input`.

### Step 4: Runtime registry, transport selection, preflight (REQ-6, REQ-8)
**Files**: `scripts/alongkit/runner/registry.py`, `scripts/alongkit/runner/__init__.py`, `scripts/alongkit/orchestrator.py`,
`scripts/alongkit/orchestration_profiles.py`, `scripts/alongkit/service_config.py`, `scripts/alongkit/commands/config.py`,
`scripts/alongkit/commands/orchestrator.py`, `scripts/alongkit/commands/ops.py`, `tests/test_runtime_registry.py` (new)
- Registry entries per Design 5; `RUNNER_MAP`, `ORCHESTRATOR_RUNTIMES`, `VALID_RUNTIMES`, `_get_runner_class`,
  `commands/config.py` validation, `commands/orchestrator.py` `--runtime` choices and `commands/ops.py` lists are
  derived from it. The existing names stay importable (derived tuples), so callers and tests keep working.
- `--transport acp|oneshot` on `along orchestrate` (issue and pipeline), role/stage `transport`, repo
  `runtimes.<name>.transport` via `repoconfig.load_repo_config()`; precedence CLI > stage/role > repo > registry default.
- `service_config.preflight_runtime()` (~677) checks the spec: binary or `npx` cache, minimum versions, OS
  (agy: Windows only), Codex hook trust as decided by Order 18, POSIX hook command runnable (Order 17). A failed
  ACP preflight with an available oneshot runner falls back with a visible warning; never silently.

### Step 5: Conformance replay, live stream, docs (REQ-3, REQ-7)
**Files**: `tests/test_acp_conformance_replay.py` (new), `tests/fixtures/acp/*` (read only; new recordings only
through the probe), `scripts/alongkit/daemon.py`, `dashboard/api/runs_api.py`, `docs/topic--agent-run-protocol.md`,
`docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`
- A fake stdio agent replays the recorded client<-agent messages of each fixture into `AcpRunner` over real pipes
  (no network, no installed agent) and asserts: handshake recorded, the `RunEvent` sequence (`seq` 1..N, tool calls,
  messages, usage), permission -> escalation file -> answer, cancel, resume, the opencode `-32603` Stop case
  (`tests/fixtures/acp/opencode/create-allow.ndjson`, `deny-allow.ndjson`), session-key binding. One test class per
  runtime: `opencode`, `claude`, `agy`, `codex`, `codex-local`.
- New fixtures (for example Linux runs after Orders 17/18) are recorded with `tests/conformance/acp_probe.py
  --inference <endpoint>` and `ALONG_HOME` set to a temp copy of `tests/along-home/`, redacted by the probe; opt-in,
  never part of the default suite.
- Daemon and dashboard SSE show schema 2 tool/message progress during a stage.
- Smoke (operator, host): `along orchestrate <slug> --runtime opencode --transport acp` on the host local endpoint;
  Windows only: the same with `--runtime agy`.
- Docs: the three topics above; `along kb-sync`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_run_event_schema.py tests/test_acp_client.py tests/test_acp_escalation.py tests/test_runtime_registry.py tests/test_acp_conformance_replay.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_alongkit.py tests/test_config_cli.py tests/test_daemon.py tests/test_orchestration_profiles.py tests/test_pipeline_orchestrator.py tests/test_acp_probe_logger.py tests/test_autonomous_gate_profile.py -q`
- `pnpm --dir packages/dashboard-ui run typecheck` and `pnpm --dir packages/dashboard-ui run test` if dashboard event types change
- Full suite once at the end; `python scripts/along_kb_sync.py --check`, `along sanitize`, `along lint`

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 versioned run event schema with `seq`, stage events in it | 1 |
| REQ-2 ACP client bridge, handshake recorded | 2 |
| REQ-3 append-only transcript, incremental streaming | 1, 2, 5 |
| REQ-4 permissions and questions via the escalation files, fail closed, no bypass modes | 2, 3 |
| REQ-5 session key and run id set before launch | 2 (Design 7) |
| REQ-6 spike rollout order, oneshot fallback selectable | 4 (Design 5) |
| REQ-7 offline conformance replay per bridged runtime | 5 |
| REQ-8 one data-driven runtime registry | 4 |

## Risks & Edge Cases
- `npx` cold start (5-20 s) and nested `cmd.exe -> node -> agent` trees on Windows: separate handshake timeout,
  tree kill on cancel.
- Core dependency budget: the SDK stays in the `acp` extra; `tests/test_alongkit.py` dependency checks must pass.
- Fixtures were recorded on 2026-12-12..17 with pinned adapter versions; a version bump needs a new recording,
  so the pins live in the registry and the replay test asserts them against the fixture handshake.
- `agy` subscription and Codex account e-mail: fixtures are already redacted; the bridge redacts live transcripts
  the same way (`[REDACTED_EMAIL]`).
- Shared files with earlier plans: `service_config.py`, `orchestration_profiles.py`, `commands/config.py` (Order 8),
  `inference.py` (Order 19, not edited here), `hooks/escalation.py` (`feat--agent-execution-gate-telegram`). Rebase
  on them; do not re-implement their parts.

## Operator decisions (2026-12-18)
- Q1 Codex transport: registry default `oneshot` for Codex everywhere except where hooks are trusted
  (`runtime_home.CODEX_ACP_HOOKS_TRUSTED`, Order 18); ACP becomes the default once its replay and one live run pass.
- Q2 End-to-end acceptance runs on `opencode` over ACP with the host-configured inference endpoint. Antigravity is
  tested only on the Windows host (manual check), not in Docker, until a separate key exists. Ticket acceptance
  criteria updated accordingly.
- Q3 Title renamed to "ACP runtime bridge and unified run event model" (key unchanged).
- No "main" runtime: the rollout order (opencode, claude, agy, codex) is only the implementation sequence. Which
  runtime a run uses comes from configuration: stage / role / `--runtime`, else the configured default runtime
  (`along config set --runtime`); which endpoint it uses: stage `inference:` / `--inference`, else
  `inference.default`. The bridge adds a transport per runtime (`acp` / `oneshot`), not a new selection rule.
- Container runs (conformance recordings, Linux replays) use the standard layout from debt--docker-config-and-env-file:
  config by read-only bind mount, values by `env_file`.
