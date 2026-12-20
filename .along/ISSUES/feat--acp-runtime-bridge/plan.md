# Plan: ACP runtime bridge and unified run event model (revision 2, post-spike)

Execution Mode: Role-Based
Order: 23
Depends on: `debt--unified-repo-config-yaml` (8, the only repo config reader), `feat--repo-test-along-home` (16, config for opt-in probe recordings), `bug--linux-container-acp-hook-gaps` (17) and `bug--codex-acp-headless-gaps` (18) (decide which runtimes may default to ACP on Linux and for Codex), `feat--harness-config-only-routing` (19, the single inference launch resolver `inference.prepare_launch()` the bridge calls; 19 also edits `orchestrator._instantiate_stage_runner` / `_resolve_stage_inference` / `_unsupported_stage_option`, `commands/ops.py` `along run` and `runner/base.py`, which Steps 5 and 7 here edit after it: rebase, keep 19's resolution and add transport selection after it). Shares `scripts/alongkit/session.py` with Order 13 (ledger helpers) and Order 24 (bindings): this plan edits only `unrecorded_files`. Soft: `task--orchestration-runner-reliability-followup` (22, manual cancel baseline), `feat--agent-execution-gate-telegram` (not in the global order; Step 5 reuses its escalation channel if it landed).
Touches: `scripts/alongkit/acp/__init__.py` (new), `scripts/alongkit/acp/events.py` (new), `scripts/alongkit/acp/client.py` (new), `scripts/alongkit/acp/models.py` (new), `scripts/alongkit/runner/acp_runner.py` (new), `scripts/alongkit/runner/registry.py` (new), `scripts/alongkit/runner/__init__.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/orchestration_profiles.py`, `scripts/alongkit/service_config.py`, `scripts/alongkit/commands/config.py`, `scripts/alongkit/commands/orchestrator.py`, `scripts/alongkit/commands/ops.py`, `scripts/alongkit/daemon.py`, `scripts/alongkit/handoff.py`, `scripts/alongkit/session.py`, `scripts/alongkit/hooks/escalation.py`, `scripts/along_hook.py`, `scripts/alongkit/runner/base.py` (`ENV_ALLOW` only), `dashboard/api/runs_api.py`, `dashboard/core/watcher.py`, `pyproject.toml`, `tests/support/fake_acp_agent.py` (new), `docs/topic--agent-run-protocol.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`, tests listed per step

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

The design above is split into nine commits. Each step is independently committable (`/along-commit`, bound to
`feat--acp-runtime-bridge`): it leaves the suite green, the default transport stays `oneshot` for every runtime
until Step 7 lands, and each step ends with its own done check. Steps 1-2 are the old Step 1, 3-4 the old Step 2,
5 the old Step 3, 6-7 the old Step 4, 8-9 the old Step 5. Line numbers verified 2026-12-18; Orders 8 and 19 land
before this plan and move them, so re-locate by function name.

### Step 1: Run event schema 2 module (REQ-1)
**Files**: `scripts/alongkit/acp/__init__.py` (new, empty package marker with a docstring),
`scripts/alongkit/acp/events.py` (new), `tests/test_run_event_schema.py` (new)
- `RUN_EVENT_SCHEMA = 2`; `RUN_EVENT_KINDS: frozenset` with exactly the kinds of Design 2.
- `@dataclass RunEvent` with the Design 2 envelope fields; `to_dict()` drops nothing (None stays None).
- `validate_run_event(d: dict) -> List[str]` (list of problems, empty when valid): `schema == 2`, `seq` int >= 1,
  `run_id` non-empty, `kind` in `RUN_EVENT_KINDS`, `data` a dict.
- `class RunEventAssembler(run_id, events_path, *, session_key=None, slug=None, listener=None,
  transcript_path=None)`: `emit(kind, *, stage_id=None, role=None, runtime=None, turn_id=None, item_id=None,
  data=None) -> dict`; `seq` starts at 1 and, when `events_path` exists, continues after the highest `seq` found
  there (resume). Append is one JSON line (`ensure_ascii=True`) under `textio.file_lock(events_path + ".lock")`
  (`textio.py` 187). `listener(event)` is called after the write; exceptions in it are swallowed. Text in
  `data` passes `telemetry.redactor.Redactor` (`telemetry/redactor.py` 91) plus the e-mail pattern
  (`[REDACTED_EMAIL]`, same regex as `acp_probe.RE_EMAIL` line 104). When `transcript_path` is set,
  `message.delta` / `thought.delta` are coalesced and written to it as one `message.completed` /
  `thought.completed` line on the matching completed event or on `close()`.
- Tests (`tests/test_run_event_schema.py`, temp dir via `tempfile.TemporaryDirectory`, no `ALONG_HOME` use):
  `test_seq_is_monotonic_from_one`, `test_seq_continues_after_existing_file`, `test_validate_rejects_bad_events`
  (wrong schema, seq 0, unknown kind each return a non-empty list), `test_email_is_redacted`,
  `test_deltas_coalesce_into_transcript` (three deltas -> one completed line), `test_listener_error_is_swallowed`.
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_run_event_schema.py tests/test_alongkit.py -q` passes (`test_alongkit.py` checks the new helpers live in `alongkit/`).

### Step 2: Orchestrator emits schema 2; dual-schema readers; wrap accepts transcripts (REQ-1, REQ-3)
**Files**: `scripts/alongkit/orchestrator.py` (`CrossRuntimeOrchestrator._emit_event` ~209-244,
`PipelineOrchestrator._emit_event` ~1223-1250), `scripts/alongkit/daemon.py` (`_fold_events` ~355),
`dashboard/api/runs_api.py` (`stream_supervisor_run_events` ~194-240; tail helper `dashboard/core/watcher.py`
`tail_run_events_sse` ~112), `scripts/alongkit/session.py` (`unrecorded_files` ~1938-1993),
`tests/test_run_event_schema.py`, `tests/test_daemon.py`, `tests/test_pipeline_orchestrator.py`
- Both `_emit_event` keep their signature and return value; they build the event through one
  `RunEventAssembler` per orchestrator (created lazily with `self.run_id` and `self.events_file`), with
  `kind` mapped from the old `event` name. The names emitted today (verified 2026-12-18, the only seven) map as:
  `run_started` -> `run.started`, `stage_started` -> `stage.started`, `stage_retry` -> `stage.retrying`,
  `needs_input` -> `run.needs_input`, `run_finished` -> `run.finished`, `stage_finished` -> `stage.completed`
  when its `status` is a success status of the caller, else `stage.failed`, `stage_skipped` -> `stage.completed`
  with `data.status == "skipped"` (Decisions taken, D5). Put the table in `acp/events.py` as
  `LEGACY_EVENT_TO_KIND`. The old fields move into `data`; the dict also keeps the key `event` with the old name
  and the old top-level fields, so existing readers and tests keep working.
- `daemon._fold_events` (branches at ~365-412): read the type as `ev.get("event")`, else the legacy name derived
  from `kind` (inverse of `LEGACY_EVENT_TO_KIND`, `stage.completed` with `data.status == "skipped"` ->
  `stage_skipped`, `stage.completed` / `stage.failed` -> `stage_finished`), and stage fields from `ev` or
  `ev["data"]`; events of other schema 2 kinds (tool, message, usage) are ignored by the fold.
- `runs_api` / `tail_run_events_sse`: when a line has `seq`, use it as the SSE `id:`; schema 1 lines keep the
  current line-number id.
- `session.unrecorded_files`: treat `runs/<id>.transcript.log` and `runs/<id>.transcript.ndjson` as recorded.
- Tests: `test_orchestrator_emits_schema2_with_legacy_event_key` (pipeline dry run with `runner_factory` fake:
  every line has `schema == 2`, `seq` 1..N, and `event`), `test_fold_reads_schema1_and_schema2` in
  `tests/test_daemon.py` (same stage outcome from a schema 1 file and a schema 2 file),
  `test_unrecorded_files_accepts_transcripts` (both suffixes not reported; `foo.bin` still reported).
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_run_event_schema.py tests/test_daemon.py tests/test_pipeline_orchestrator.py tests/test_parallel_closeout.py -q` passes with no existing test edited.

### Step 3: Stdio JSON-RPC client and optional SDK models (REQ-2)
**Files**: `scripts/alongkit/acp/client.py` (new), `scripts/alongkit/acp/models.py` (new), `pyproject.toml`,
`tests/support/fake_acp_agent.py` (new), `tests/test_acp_client.py` (new)
- `class AcpStdioClient(argv, *, cwd, env, handshake_timeout=120.0, request_timeout=None)`, hardened from
  `tests/conformance/acp_probe.py` `AcpClient` (~339-475; copy the logic, do not import from `tests/`):
  `start()`, `request(method, params, timeout) -> result` (raises `AcpRpcError(code, message, data)` on a JSON-RPC
  error), `notify(method, params)`, `on_notification(callback)`, `on_request(method, handler)` for agent-to-client
  requests (`session/request_permission`, `fs/*` answered with method-not-found unless a handler is set),
  `close()` that calls `proc.kill_process_tree(popen)` (`proc.py` 453) and joins the reader thread.
  Framing: one JSON object per line on stdin/stdout; stderr drained to a bounded buffer.
- `acp/models.py`: `validate_payload(method, payload) -> None`; imports `acp` (the `agent-client-protocol`
  package) inside a `try`, and is a no-op when it is not installed. The core path never imports `acp`.
- `pyproject.toml`: new extra `acp = ["agent-client-protocol>=<version pinned at implementation, the latest
  release that day>"]` under `[project.optional-dependencies]` (~29); `dependencies` (~25) unchanged.
- `tests/support/fake_acp_agent.py`: a stdlib script `python fake_acp_agent.py <fixture.ndjson>` that reads the
  fixture's agent->client lines and answers each client request with the recorded response (match by method and
  order), emitting recorded notifications in between. Used by Steps 3, 4, 5 and 8.
- Tests (`tests/test_acp_client.py`, `sys.executable` + fake agent, temp cwd): `test_initialize_round_trip`
  (`tests/fixtures/acp/opencode/handshake.ndjson`: result has `agentCapabilities`), `test_rpc_error_raises_acp_rpc_error`,
  `test_agent_request_dispatched_to_handler`, `test_close_kills_child` (child pid gone after `close()`),
  `test_handshake_timeout` (agent that never answers -> `TimeoutError` within the timeout + 2 s),
  `test_core_does_not_import_sdk` (`acp/client.py` and `acp/events.py` contain no `import acp`).
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_acp_client.py tests/test_alongkit.py -q` passes (dependency budget check included).

### Step 4: `AcpRunner`: handshake, modes, resume, correlation, Stop normalization (REQ-2, REQ-3, REQ-5)
**Files**: `scripts/alongkit/runner/acp_runner.py` (new), `scripts/alongkit/handoff.py` (add
`get_transcript_ndjson_path(repo_root, slug, run_id)` next to `get_transcript_path` ~202), `tests/test_acp_client.py`
- `class AcpRunner(BaseRunner)` (`runner/base.py`; `execute_run` ~408): constructor takes the normal runner kwargs
  plus `spec` (a `RuntimeSpec`, Step 6; until Step 6 lands, a plain dict with `acp_command`, `hook_runtime`,
  `role_modes`). Not registered anywhere in this step (no runtime selects it yet).
- Env: `BaseRunner.ENV_ALLOW` (~127) filtering as today, plus the launch env from
  `inference.prepare_launch(runtime, name, ensure_endpoint=not dry_run)` (Order 19), plus `ALONG_ISSUE_SLUG`,
  `ALONG_DAEMON_RUN_ID`, `ALONG_ESCALATION_DIR`; drop host agent vars (same lists as `acp_probe._HOST_AGENT_VARS`
  ~279 and its prefix list; define them in `acp/client.py` as `HOST_AGENT_VARS` / `HOST_AGENT_VAR_PREFIXES`).
- Write `<run_id>.agent.json` (`daemon.get_run_agent_path` 154) with the child pid; kill the tree on cancel,
  timeout and `BaseException`.
- `initialize` -> `run_record["acp_capabilities"]` (agent info, capabilities, modes, auth methods; e-mail redacted);
  emit `session.initialized`.
- `session/new` with `cwd`, MCP servers, the Along role brief (via `_meta` system prompt append where advertised,
  else as the first prompt turn); `session/set_mode` from the role mode table (non-bypass modes only: `plan` /
  `read-only` for scout and reviewer, `acceptEdits` / `accept-edits` / `auto` / `workspace-write` for implementer);
  a role with no non-bypass mode advertised fails the stage with `stage.failed` reason
  `"no non-bypass ACP mode for role <role>"`.
- Right after `session/new` / `session/resume`: `session.bind_session(repo_root, slug, key=f"{hook_runtime}--{acp_session_id}")`
  (as `acp_probe.bind_probe_session` ~561) and store `acp_session_id` in the run record.
- Resume: run record has `acp_session_id` and the agent advertises `loadSession` / `resume` -> `session/resume`
  (or `session/load`), else `session/new` with the brief.
- `session/update` notifications -> `RunEventAssembler.emit` (kinds of Design 2); transcript
  `handoff.get_transcript_ndjson_path(...)` (`<run_id>.transcript.ndjson`, redacted, compacted) plus the existing
  `.transcript.log` summary through `get_transcript_path`.
- Stop normalization (Design 7): `AcpRpcError` with code `-32603` from `session/prompt` and a Stop denial event in
  the session ledger with `ts` >= turn start -> one corrective `session/prompt` with the denial reason; a second
  `-32603` -> `stage.failed` with the gate reason, no exception escapes.
- Tests (in `tests/test_acp_client.py`, temp repo with `.along/ISSUES`, `ALONG_HOME` = temp dir,
  `inference.prepare_launch` patched to return a fake endpoint/launch): `test_runner_records_capabilities`,
  `test_runner_binds_hook_session_key` (binding file `opencode--<id>` exists, slug matches),
  `test_child_env_has_correlation_vars_and_no_host_agent_vars`, `test_role_mode_never_bypass` (implementer on the
  claude fixture picks `acceptEdits`, never `bypassPermissions`), `test_resume_uses_session_resume`
  (`opencode/resume.ndjson`), `test_stop_denial_gets_one_corrective_prompt` (`opencode/deny-allow.ndjson` +
  a ledger Stop denial: exactly one extra prompt, then `stage.failed` on the second error).
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_acp_client.py tests/test_run_event_schema.py tests/test_runtime_adapters.py -q` passes.

### Step 5: File escalation channel for permissions and questions (REQ-4)
**Files**: `scripts/alongkit/hooks/escalation.py` (today only the in-memory handler, `set_escalation_handler` 58,
`get_escalation_handler` 64, `reset_escalation_handler` 69), `scripts/along_hook.py`,
`scripts/alongkit/runner/acp_runner.py`, `scripts/alongkit/runner/base.py` (`ENV_ALLOW` ~127 gets
`ALONG_ESCALATION_DIR`, `ALONG_ESCALATION_TIMEOUT`, `ALONG_DAEMON_RUN_ID`), `tests/test_acp_escalation.py` (new)
- First run `git grep -n FileEscalationHandler scripts/`. If `feat--agent-execution-gate-telegram` has landed it,
  skip the escalation.py part and use its functions. Otherwise add to `hooks/escalation.py`:
  `class FileEscalationHandler(directory, timeout)`, `write_escalation_request(directory, record) -> str` (atomic
  write of `<req_id>.request.json` with the Design 3 record), `await_escalation_decision(directory, req_id,
  timeout) -> Optional[dict]` (polls `<req_id>.decision.json` every 0.25 s, returns None on timeout),
  `withdraw_escalation(directory, req_id)` (writes `<req_id>.withdrawn.json`). `along_hook.py` /
  `route_escalation()` registers `FileEscalationHandler(os.environ["ALONG_ESCALATION_DIR"], timeout)` when that
  variable is set; `ALONG_ESCALATION_TIMEOUT` default 120 s, as in the `feat--agent-execution-gate-telegram` plan
  (Decisions taken, D4). Hook timeout or reject -> fail-closed DENY.
- `AcpRunner`: `session/request_permission` -> request with `source: "acp"`, `kind: "tool"`; decision approve ->
  `allow_once` (or the chosen `option_id` when it is not an `allow_always` kind), reject or timeout ->
  `reject_once`; `allow_always` is never chosen automatically; on `session/cancel` the request is withdrawn.
- Agent questions -> `.along/.session/<slug>/questions/<id>.md` (already allowed by `unrecorded_files`) plus a
  `kind: "question"` request; emit `question.opened` and `run.needs_input`; the run record status moves to
  `needs-input`.
- Tests (`tests/test_acp_escalation.py`, temp dirs, `ALONG_HOME` temp): `test_permission_request_writes_escalation_file`
  (`opencode/create-allow.ndjson`: one `*.request.json` with `source == "acp"`, `kind == "tool"`),
  `test_approve_answers_allow_once`, `test_timeout_rejects_once` (timeout 0.2 s -> agent receives `reject_once`),
  `test_allow_always_never_auto_selected`, `test_cancel_withdraws_request`, `test_hook_uses_file_handler_when_dir_set`
  (`along_hook` with `ALONG_ESCALATION_DIR`: a hook escalation writes the same record shape with `source == "hook"`),
  `test_question_moves_run_to_needs_input`.
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_acp_escalation.py tests/test_acp_client.py tests/test_autonomous_gate_profile.py -q` passes.

### Step 6: One runtime registry; existing lists derived from it (REQ-8)
**Files**: `scripts/alongkit/runner/registry.py` (new), `scripts/alongkit/runner/__init__.py` (`RUNNER_MAP` 25),
`scripts/alongkit/orchestrator.py` (`ORCHESTRATOR_RUNTIMES` 46), `scripts/alongkit/orchestration_profiles.py`
(`VALID_RUNTIMES` 37), `scripts/alongkit/service_config.py` (`_get_runner_class` 626), `scripts/alongkit/commands/config.py`
(validation 245-248), `scripts/alongkit/commands/orchestrator.py` (`--runtime` choices 40, role choices 166-169),
`scripts/alongkit/commands/ops.py` (`runner_choices` / `adapter_choices` 204-205), `tests/test_runtime_registry.py` (new)
- `RuntimeSpec` per Design 4 (frozen dataclass) and `REGISTRY: Tuple[RuntimeSpec, ...]` with the Design 5 rows;
  `inference_api` is a property reading `inference.RUNTIME_API_MAP` (inference.py 47; aliases 37), not a copy.
  Helpers: `get_spec(name) -> Optional[RuntimeSpec]` (alias aware), `oneshot_runtime_names() -> Tuple[str, ...]`
  (canonical + aliases with a oneshot runner, same order as today's `RUNNER_MAP`), `all_runtime_names()`.
- Derive: `RUNNER_MAP = {name: spec.oneshot_runner_cls ...}` with exactly today's keys;
  `ORCHESTRATOR_RUNTIMES` and `VALID_RUNTIMES` = `oneshot_runtime_names()` (unchanged contents in this step);
  `_get_runner_class` uses `get_spec`; `commands/config.py`, `commands/orchestrator.py` and `commands/ops.py`
  keep their call sites and read the derived names. `antigravity` / `agy` stay mapped to the IDE launcher
  `AntigravityRunner` for `along run` (Design 4).
- Tests (`tests/test_runtime_registry.py`): `test_derived_lists_match_previous_values` (literal tuples copied from
  today's code), `test_aliases_resolve_to_one_spec`, `test_inference_api_not_copied` (patching
  `inference.RUNTIME_API_MAP` changes `spec.inference_api`), `test_config_set_runtime_validates_against_registry`.
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_registry.py tests/test_config_cli.py tests/test_orchestration_profiles.py tests/test_pipeline_orchestrator.py tests/test_runtime_adapters.py -q` passes with no existing test edited.

### Step 7: Transport selection, `--transport`, ACP preflight with visible fallback (REQ-6)
**Files**: `scripts/alongkit/orchestrator.py` (`CrossRuntimeOrchestrator._instantiate_runner` ~290-330,
`PipelineOrchestrator._instantiate_stage_runner` ~1541-1590, `_unsupported_stage_option` ~1592-1615),
`scripts/alongkit/orchestration_profiles.py` (role/stage `transport` key), `scripts/alongkit/commands/orchestrator.py`
(`--transport`), `scripts/alongkit/service_config.py` (`preflight_runtime` 677), `scripts/alongkit/runner/registry.py`,
`tests/test_runtime_registry.py`, `tests/test_pipeline_orchestrator.py`
- `registry.select_transport(runtime, *, cli=None, stage=None, role_cfg=None, repo_cfg=None) -> str`: precedence
  CLI > stage/role `transport` > repo `runtimes.<name>.transport` (from `repoconfig.load_repo_config()`, Order 8)
  > `spec.default_transport`; value must be `acp` or `oneshot` else `ValueError("transport must be acp or oneshot")`.
- `registry.preflight_acp(spec) -> Optional[str]` (reason string when ACP cannot run): binary or `npx` on PATH,
  minimum versions from `spec.min_versions` (`opencode >= 2.3.2`, Node `>= 22.15` for codex), OS (agy: Windows
  only, message `"agy acp is BLOCKED on this OS (Windows host only)"`), Codex: `runtime_home.CODEX_ACP_HOOKS_TRUSTED`
  (Order 18) else reason, POSIX: installed hook command runnable (Order 17 check).
- In both instantiate methods, after the runtime is known and AFTER Order 19's `prepare_launch` result is in
  `runner_kwargs["inference"]`: when `runner_factory is None` and the selected transport is `acp`, run
  `preflight_acp`; no reason -> `AcpRunner(spec=..., **runner_kwargs)`; a reason and a oneshot runner exists ->
  print `"[Warning] ACP unavailable for <runtime>: <reason>; using oneshot"` to stderr, record
  `transport_fallback` in the run record and use the oneshot runner; a reason and no oneshot runner (agy on
  Linux) -> raise `RuntimeNotConfiguredError` with the reason. `antigravity`/`agy` with transport `oneshot` keep
  today's `AntigravityRunner` branch.
- `--transport acp|oneshot` on `along orchestrate` (issue and pipeline parsers in `commands/orchestrator.py`).
- `service_config.preflight_runtime`: accepts `agy`/`antigravity` only through the registry; message text unchanged otherwise.
- Defaults in `REGISTRY` per Design 5 and operator decision Q1: opencode `acp`, claude `acp`, agy `acp` (Windows),
  codex `oneshot` unless `CODEX_ACP_HOOKS_TRUSTED`, pi / deepseek / dsh / generic `oneshot`.
- Tests: `test_transport_precedence` (all four levels), `test_bad_transport_value_rejected`,
  `test_acp_preflight_failure_falls_back_with_warning` (opencode version patched to `2.3.1`: oneshot runner chosen,
  warning on stderr, `transport_fallback` in record), `test_agy_on_linux_is_blocked` (`sys.platform` patched to
  `linux`), `test_codex_defaults_to_oneshot_without_trusted_hooks`, `test_oneshot_still_selectable_per_runtime`.
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_registry.py tests/test_pipeline_orchestrator.py tests/test_orchestration_profiles.py tests/test_config_cli.py -q` passes.

### Step 8: Conformance replay per bridged runtime (REQ-7)
**Files**: `tests/test_acp_conformance_replay.py` (new), `tests/support/fake_acp_agent.py`; `tests/fixtures/acp/*`
read only (`opencode`: handshake, create-allow, deny-allow, cancel, resume; same layout in `claude`, `agy`,
`codex`, `codex-local`)
- One test class per runtime (`TestOpencodeReplay`, `TestClaudeReplay`, `TestAgyReplay`, `TestCodexReplay`,
  `TestCodexLocalReplay`), each driving `AcpRunner` over real pipes through the fake agent with the fixture
  files of its folder (a fixture missing for a runtime is skipped with `self.skipTest("no <name> fixture")`).
  Assertions per fixture: handshake in `acp_capabilities`; `RunEvent` `seq` 1..N without gaps; tool calls,
  messages and usage present as in the matching `*.summary.json`; permission -> escalation file -> answer;
  cancel -> `turn.cancelled` and child killed; resume -> `session/resume` sent; opencode `-32603` Stop case;
  session-key binding; the adapter version in the handshake equals `spec.acp_pinned_package` version.
- Hermetic: temp repo, `ALONG_HOME` temp dir, no network, no installed agent. New recordings (Linux runs after
  Orders 17/18) only with `tests/conformance/acp_probe.py --inference <endpoint>` and `ALONG_HOME` = temp copy of
  `tests/along-home/`, opt-in, never in the default suite.
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_acp_conformance_replay.py tests/test_acp_probe_logger.py -q` passes.

### Step 9: Live stream in daemon and dashboard, docs, smoke (REQ-3)
**Files**: `scripts/alongkit/daemon.py`, `dashboard/api/runs_api.py`, `dashboard/core/watcher.py`,
`docs/topic--agent-run-protocol.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`;
`packages/dashboard-ui/` only if its event types must accept `kind` / `seq`
- The daemon worker passes a `listener` to the assembler so schema 2 tool/message events reach the run events file
  during the stage (no buffering until exit); SSE replays from `Last-Event-ID` by `seq`.
- Test: `test_sse_streams_schema2_progress_during_stage` in `tests/test_daemon.py` (events appended while the
  fake stage runs are visible to `tail_run_events_sse` before the stage ends; resume by `Last-Event-ID`).
- Docs: schema 2 envelope and kinds, transport selection and fallback, `--transport`, escalation files; then
  `along kb-sync`.
- Smoke (operator, host, not automated): `along orchestrate <slug> --runtime opencode --transport acp` on the host
  local endpoint; Windows host only: the same with `--runtime agy` (manual check).
- Done check: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_daemon.py -q` passes;
  `python scripts/along_kb_sync.py --check` exit 0; dashboard `typecheck` and `test` pass when `packages/dashboard-ui` changed.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_run_event_schema.py tests/test_acp_client.py tests/test_acp_escalation.py tests/test_runtime_registry.py tests/test_acp_conformance_replay.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_alongkit.py tests/test_config_cli.py tests/test_daemon.py tests/test_orchestration_profiles.py tests/test_pipeline_orchestrator.py tests/test_acp_probe_logger.py tests/test_autonomous_gate_profile.py tests/test_runtime_adapters.py -q`
- `pnpm --dir packages/dashboard-ui run typecheck` and `pnpm --dir packages/dashboard-ui run test` if dashboard event types change
- Full suite once at the end; `python scripts/along_kb_sync.py --check`, `along sanitize`, `along lint`

## Commands (in order)
1. After each step: its "Done check" command -> all pass, no existing test edited.
2. After Step 9: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_run_event_schema.py tests/test_acp_client.py tests/test_acp_escalation.py tests/test_runtime_registry.py tests/test_acp_conformance_replay.py -q` -> pass.
3. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_alongkit.py tests/test_config_cli.py tests/test_daemon.py tests/test_orchestration_profiles.py tests/test_pipeline_orchestrator.py tests/test_acp_probe_logger.py tests/test_autonomous_gate_profile.py tests/test_runtime_adapters.py -q` -> pass.
4. `pnpm --dir packages/dashboard-ui run typecheck` then `pnpm --dir packages/dashboard-ui run test` (only if `packages/dashboard-ui` changed) -> pass.
5. `python .along/scripts/test.py -q` (full suite, once) -> pass; a failure in untouched code is filed as a new issue, not fixed here.
6. `python scripts/along_kb_sync.py --check` -> exit 0.
7. `along lint <every changed file>` -> no findings; `along sanitize` -> no findings.
8. Operator smoke (host): `along orchestrate <slug> --runtime opencode --transport acp` -> stage completes,
   dashboard shows live tool/message events, `<run_id>.transcript.ndjson` exists. Windows host: same with `--runtime agy`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 versioned run event schema with `seq`, stage events in it | 1, 2 |
| REQ-2 ACP client bridge, handshake recorded | 3, 4 |
| REQ-3 append-only transcript, incremental streaming | 1, 2, 4, 9 |
| REQ-4 permissions and questions via the escalation files, fail closed, no bypass modes | 4, 5 |
| REQ-5 session key and run id set before launch | 4 (Design 7) |
| REQ-6 spike rollout order, oneshot fallback selectable | 6, 7 (Design 5) |
| REQ-7 offline conformance replay per bridged runtime | 8 |
| REQ-8 one data-driven runtime registry | 6 |

## Definition of done
- [x] "Run event schema documented in `docs/` and validated by tests; one run id across daemon, worker and
  events": Steps 1, 2, 9 (`tests/test_run_event_schema.py`, `test_orchestrator_emits_schema2_with_legacy_event_key`,
  `docs/topic--agent-run-protocol.md`).
- [ ] "`along orchestrate` can run an issue role on OpenCode over ACP with the host-configured inference endpoint
  end to end, live events in the dashboard, persisted transcript": Steps 4, 7, 9 and Commands item 8 (operator smoke).
- [ ] "Antigravity (`agy acp`) passes the same run as a manual check on the Windows host": Commands item 8,
  Windows part (operator); `test_agy_on_linux_is_blocked` passes.
- [x] "A permission request from an ACP agent appears as an escalation file and is answered through the same
  channel as hook escalations": Step 5 tests.
- [x] "Resume of an interrupted ACP run continues the agent session when the runtime advertises resume":
  `test_resume_uses_session_resume` and the replay resume assertions.
- [x] "Conformance replay tests pass for every bridged runtime; one-shot fallback still selectable": Step 8,
  `test_oneshot_still_selectable_per_runtime`.
- [x] "Automated tests passing": Commands items 1-5 (`ALONG_NO_XDIST=1` `along wrap --keep-open` passed full suite, 2787 items collected; prior 32-worker run was 2754 passed, 32 skipped, 1 xdist timing flake in `test_doctor_git_budget.py::test_budget_circuit_breaker` which passed standalone 5/5).
- [x] Core dependencies unchanged (`ruamel.yaml` only); `acp` extra added; `along lint`, `along sanitize`, kb-sync check clean.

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

## Decisions taken
- D1 Codex transport: registry default `oneshot` except where `runtime_home.CODEX_ACP_HOOKS_TRUSTED` is True
  (operator decision Q1).
- D2 End-to-end acceptance on `opencode` over ACP with the host-configured endpoint; Antigravity only as a manual
  check on the Windows host, never in Docker (operator decision Q2 and addendum).
- D3 Runtime and endpoint selection unchanged: stage / role / `--runtime` first, else `defaults.runtime`; stage
  `inference:` / `--inference`, else `inference.default`. No built-in "main" runtime; the bridge only adds a
  transport per runtime (operator decision, addendum).
- D4 `ALONG_ESCALATION_TIMEOUT` default 120 s and 0.25 s polling, matching the `feat--agent-execution-gate-telegram`
  plan, so both channels behave the same. (default, operator may override)
- D5 Legacy `stage_skipped` maps to `stage.completed` with `data.status == "skipped"`, and every schema 2 stage
  event keeps the legacy `event` key and top-level fields, so schema 1 readers keep working. (default, operator may override)
- D6 The `acp` extra pins `agent-client-protocol` to the latest release on the day Step 3 is implemented; core
  dependencies stay `ruamel.yaml` only. (default, operator may override)
- D7 Replay tests skip (not fail) a runtime whose fixture folder lacks a scenario file. (default, operator may override)

## Do not
- Do not edit `scripts/alongkit/inference.py` (Order 19 owns it) or re-implement inference resolution; call
  `inference.prepare_launch()`.
- Do not add readers of `.along/config.json` or new `*_env` / `${env:...}` keys; repo policy only through
  `repoconfig.load_repo_config()`.
- Do not import `tests/conformance/acp_probe.py` from `scripts/`; copy and harden the logic.
- Do not edit or re-record `tests/fixtures/acp/*` in this ticket; new recordings only via the probe, opt-in.
- Do not make `agent-client-protocol` or `pydantic` a core dependency.
- Do not use bypass modes (`bypassPermissions`, `--dangerously-*`) on the ACP path, and never auto-select `allow_always`.
- Do not run `agy` in Docker or on Linux; do not change Antigravity's IDE launcher (`runner/antigravity.py`).
- Do not edit existing tests to make them pass; do not hand-edit projections; do not touch the real `~/.along`
  or this repo's `.along/` from tests.
- Do not re-implement `feat--agent-execution-gate-telegram` beyond the transport-independent file channel.
