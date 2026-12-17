# Plan: ACP runtime bridge and unified run event model (Antigravity first)

Execution Mode: Role-Based

Order in Line A: #4 (starts after `spike--acp-runtime-hook-parity` closes and records final Linux + Codex verdicts; `bug--orchestration-runner-reliability` and `feat--explicit-runtime-config-and-cli` are already completed in `done/`)

## Scope & Architecture

### Critical Architectural Decisions & Guardrails

1. **Core Dependency Invariant (`ADR-2026-10-29--along-core-and-dash-extra` vs REQ-2 SDK wording)**:
   - `pyproject.toml` and `alongkit.bootstrap.RUNTIME_DEPENDENCIES` enforce a strict invariant (checked by tests): **Along Core depends ONLY on `ruamel.yaml>=0.18`**.
   - The PyPI `agent-client-protocol` package pulls `pydantic>=2.0` (`pydantic-core` binary wheel), which is currently isolated to the optional `[dash]` extra. Adding `agent-client-protocol` to Core `dependencies` would break zero-extra CLI/hook installs.
   - **Resolution**:
     - Implement the stdio JSON-RPC 2.0 transport, framing, capability handshake, and ACP method/notification protocol (`initialize`, `session/new`, `session/set_mode`, `session/prompt`, `session/cancel`, `session/resume`, `session/load`, `session/update`, `session/request_permission`) in `scripts/alongkit/acp/` using pure Python stdlib (`subprocess`, `threading`, `queue`, `dataclasses`), hardened from `tests/conformance/acp_probe.py`.
     - Declare `acp = ["agent-client-protocol>=0.1.0"]` under `[project.optional-dependencies]` in `pyproject.toml` (and include `actdim-along[acp]` in `all` and `dev`). When `agent-client-protocol` is installed, `alongkit.acp.models` validates wire payloads against the official SDK models (satisfies conformance and REQ-2); when absent in minimal Core installs, the stdlib dataclass codec runs identically with zero external dependencies.

2. **Decoupling Escalation IPC from `feat--agent-execution-gate-telegram` (REQ-4)**:
   - `feat--agent-execution-gate-telegram` is still in Backlog (`scripts/alongkit/hooks/escalation.py` currently has only in-memory `set_escalation_handler()`, no `FileEscalationHandler` or `ALONG_ESCALATION_DIR`).
   - To avoid an ordering deadlock with `feat--agent-execution-gate-telegram`, Step 3 of THIS plan lands the transport-independent file-based escalation IPC in `scripts/alongkit/hooks/escalation.py` using the exact Revision 2 schema agreed in `feat--agent-execution-gate-telegram/plan.md`:
     - `ESCALATION_ENV_KEYS = ("ALONG_ESCALATION_DIR", "ALONG_ESCALATION_TIMEOUT", "ALONG_DAEMON_RUN_ID")`
     - Request file `<ALONG_ESCALATION_DIR>/esc_<12hex>.request.json`: `{schema: 1, req_id, run_id, issue_slug, source: "hook" | "acp", kind: "tool" | "question" | "plan", op_type, tool_name, redacted_detail, redacted_command, options, created_at, expires_at}` (<= 64-byte `callback_data` budget preserved).
     - Decision file `<ALONG_ESCALATION_DIR>/esc_<12hex>.decision.json` written atomically (`O_CREAT | O_EXCL`): `{schema: 1, req_id, decision: "approve" | "reject", option_id, user_id, username, decided_at}`.
     - Both `along_hook.py` (when `ALONG_ESCALATION_DIR` is set) and `AcpBridge` (`session/request_permission` and agent questions) call the same `FileEscalationHandler` / `write_escalation_request` + `await_escalation_decision` helpers, failing closed on timeout (`reject_once` / `cancelled` in ACP, `GateDecision.DENY` in hooks) and scrubbing pending escalation state if `session/cancel` withdraws the request.

3. **Data-Driven Runtime Registry (`scripts/alongkit/runner/registry.py`, REQ-8)**:
   - Today runtime lists are duplicated across 4 places (and Antigravity is missing from 3 of them!):
     1. `runner/__init__.py` `RUNNER_MAP` (lacks `antigravity` / `agy`);
     2. `orchestrator.py:46` `ORCHESTRATOR_RUNTIMES` (lacks `antigravity` / `agy` / `kimi`);
     3. `orchestration_profiles.py:37` `VALID_RUNTIMES` (lacks `antigravity` / `agy` / `kimi`);
     4. `service_config.py:626` `_get_runner_class()` (special-cases `antigravity`/`agy` -> IDE `AntigravityRunner`!).
   - Replace all four with one declarative registry `scripts/alongkit/runner/registry.py` (`RuntimeSpec` entries: `canonical_name`, `aliases`, `default_transport: "acp" | "oneshot"`, `acp_command`, `acp_pinned_package`, `hook_runtime`, `oneshot_runner_cls`, `preflight_binary`, `role_modes`, `supports_custom_inference`, `env_scrub_host_vars`).
   - Keep `AntigravityIdeLauncher` (current `runner/antigravity.py` GUI launcher used by `along run antigravity`) distinct from the orchestrator's headless `AcpRunner` for `antigravity` / `agy` (`agy acp`), while allowing `--transport acp|oneshot` (or per-runtime config `transport: oneshot`) as an instant fallback per REQ-6.

4. **Unified Run Event Model & Assembler (`scripts/alongkit/acp/events.py`, REQ-1, REQ-3, REQ-5)**:
   - One versioned NDJSON event stream per run at `.along/.session/<slug>/runs/<run_id>.events.jsonl` (`schema: 2`, backward-compatible reader in `daemon.py` `_fold_events` and dashboard `runs_api.py` for `schema: 1` records):
     - Envelope: `{schema: 2, seq: int (1..N monotonic per run_id), ts: ISO8601, run_id: str, session_key: str, slug: str, stage_id: Optional[str], role: Optional[str], runtime: str, kind: str, turn_id: Optional[str], item_id: Optional[str], data: dict}`.
     - Event `kind`s:
       - Lifecycle / orchestrator stage events (unifying `CrossRuntimeOrchestrator._emit_event` and `PipelineOrchestrator`): `run.started`, `stage.started`, `stage.completed`, `stage.failed`, `stage.retrying`, `run.needs_input`, `run.finished`.
       - Bridge session & turn events: `session.initialized` (records agent `capabilities`, modes, version), `turn.started`, `turn.completed` (`stop_reason`), `turn.cancelled`.
       - Item events (mapped from ACP `session/update` + minted `item_id` when agent omits one): `message.delta` / `message.completed` (compacted in persisted transcript, streamed incrementally to SSE), `thought.delta` / `thought.completed`, `tool_call.started`, `tool_call.updated` / `tool_call.completed`, `plan.updated`, `file_change`, `permission.requested`, `permission.resolved`, `question.opened`, `usage.updated`, `error`.
   - **Pre-launch Session Key & Correlation (REQ-5, `ADR-2026-12-09--run-telemetry-dual-source`)**:
     - Note a subtle detail discovered in `spike--acp-runtime-hook-parity`: over ACP, `agy`, `opencode`, and `claude-agent-acp` pass their ACP `sessionId` into native hook payloads (`<hook_runtime>--<ACP sessionId>`), while `ALONG_SESSION_ID` / `ALONG_SESSION_RUNTIME` / `ALONG_ISSUE_SLUG` / `ALONG_DAEMON_RUN_ID` in child env bind CLI subcommands (`along test`, `along gates ack`) and fallback runtimes.
     - Therefore: before `session/prompt`, after `session/new` (or `session/resume`) returns `acp_session_id`, `AcpBridge` ALSO writes/updates `.along/.session/bindings/<hook_runtime>--<acp_session_id>.json` bound to `(slug, approved, run_id)` AND sets `ALONG_ISSUE_SLUG`, `ALONG_DAEMON_RUN_ID`, `ALONG_ESCALATION_DIR` in the child process environment before launch! That guarantees 100% correlation between `<hook_runtime>--<acp_session_id>` ledger events and the run's stream events!
   - **Stop-Gate Normalization**:
     - Per the Windows spike table, OpenCode returns JSON-RPC `-32603` on `session/prompt` when an Along Stop hook blocks, whereas Claude feeds the Stop hook error back to the model. `AcpBridge` inspects `-32603` + recent Stop denial in the session ledger/activity trace and either delivers one corrective continuation prompt (bounded to 1 retry, matching `stop_hook_active`) or records a clean `turn.completed` / `stage.failed` gate reason rather than an opaque RPC crash.

## Steps

### Step 1: Versioned Run Event Schema, Assembler, and Dual-Schema Stream Reader (REQ-1)
- **Files**: `scripts/alongkit/acp/__init__.py` (new), `scripts/alongkit/acp/events.py` (new), `docs/topic--agent-run-protocol.md` (new or updated), `tests/test_run_event_schema.py` (new).
- Define `RunEvent`, `RunEventAssembler` (monotonic `seq` counter with atomic append + optional in-memory listener callback for daemon SSE live push, text-chunk coalescing buffer for disk hygiene, `Redactor` + email/home scrubbing), and validator `validate_run_event()`.
- Express `CrossRuntimeOrchestrator` and `PipelineOrchestrator` stage events through `RunEventAssembler` while keeping `_fold_events` in `daemon.py` and dashboard SSE endpoints reading both `schema: 1` (historical runs) and `schema: 2`.
- Verify `session.unrecorded_files()` (`session.py:1984-1988`) already permits `runs/*.json`, `runs/*.events.jsonl`, `runs/*.checkpoint.json`; add `runs/*.transcript.ndjson` (or `.transcript.log`) to `unrecorded_files()` allowlist so `along wrap` never blocks on persisted ACP transcripts!

### Step 2: Stdlib ACP Client Transport, Handshake, Session Lifecycle & Resume (REQ-2, REQ-3, REQ-5)
- **Files**: `scripts/alongkit/acp/client.py` (new), `scripts/alongkit/acp/models.py` (new, optional `agent-client-protocol` SDK bridge), `scripts/alongkit/runner/acp_runner.py` (new), `scripts/alongkit/handoff.py`, `pyproject.toml`, `tests/test_acp_client.py` (new).
- Implement `AcpStdioClient` & `AcpRunner(BaseRunner)`:
  - Host environment scrubbing (`_HOST_AGENT_VARS` / `_HOST_AGENT_VAR_PREFIXES` so parent Claude/Antigravity vars never poison child adapters) + `BaseRunner.ENV_ALLOW` + `inference.runtime_launch()` wiring.
  - Process-tree management (`<run_id>.agent.json` sidecar PID registration + `proc.kill_process_tree` on `BaseException` / cancel, preserving `bug--orchestration-runner-reliability` guarantees).
  - `initialize` -> record `agentCapabilities`, `agentInfo`, `authMethods` into `run_record["acp_capabilities"]`.
  - Session creation or resume: when `resume=True` and checkpoint/run record holds `acp_session_id` and agent advertises `loadSession` / `session/resume`, call `session/resume` (or `session/load`), falling back cleanly to `session/new` with brief context if the agent rejects stale session state.
  - System brief & mode setup: pass `cwd=worktree_or_repo_root`, registered MCP servers (if any), Along role brief (via `_meta` systemPrompt append when supported + prompt turn), and role-appropriate non-bypass ACP mode (`session/set_mode`: e.g. `read-only` / `plan` for `scout` and `reviewer`, `accept-edits` / `workspace-write` / `auto` for `implementer` so shell calls still trigger `session/request_permission` and native `PreToolUse` hooks always run!).
  - Bind `<hook_runtime>--<acp_session_id>` to the active issue in `.along/.session/bindings/` immediately after `session/new` so every native hook event correlates with `run_id` (REQ-5).
  - Persist redacted append-only NDJSON transcript (`<run_id>.transcript.ndjson`) and summary `.transcript.log`, streaming `RunEvent`s live to `<run_id>.events.jsonl`.

### Step 3: Unified File-Based Escalation Routing for ACP Permissions & Questions (REQ-4)
- **Files**: `scripts/alongkit/hooks/escalation.py`, `scripts/along_hook.py`, `scripts/alongkit/acp/client.py`, `dashboard/api/runs_api.py` (if live run status exposes pending escalations), `tests/test_acp_escalation.py` (new).
- Implement `ESCALATION_ENV_KEYS`, `FileEscalationHandler`, `write_escalation_request()`, and `await_escalation_decision()` in `alongkit.hooks.escalation` (if not already landed by `feat--agent-execution-gate-telegram`), auto-wired in `along_hook.py` when `ALONG_ESCALATION_DIR` is set.
- Route ACP `session/request_permission` requests in `AcpStdioClient` through `write_escalation_request(source="acp", kind="tool", options=...)` -> `await_escalation_decision()`:
  - Map `"approve"` (or explicit `option_id`) to `allow_once` (never `allow_always` by default in autonomous mode), `"reject"` or timeout to `reject_once` (fail-closed).
  - On `session/cancel` or process exit while waiting, mark the escalation file withdrawn (`status: "withdrawn"`) so late operator clicks cannot apply to dead turns.
- Route structured agent questions into `.along/.session/<slug>/questions/<id>.md` + `source="acp", kind="question"` escalation record, transitioning the run cleanly to `needs-input` when interactive answer is required across restarts.

### Step 4: Data-Driven Runtime Registry, Rollout Order & One-Shot Fallback (REQ-6, REQ-8)
- **Files**: `scripts/alongkit/runner/registry.py` (new), `scripts/alongkit/runner/__init__.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/orchestration_profiles.py`, `scripts/alongkit/service_config.py`, `scripts/alongkit/commands/config.py`, `tests/test_runtime_registry.py` (new).
- Centralize all runtime metadata in `runner/registry.py`:
  - Runtimes registered following the final verdict of `spike--acp-runtime-hook-parity` (default rollout order: `opencode` via `opencode acp` [`@opencode/cli >= 2.3.2`], `claude`/`claude-code` via pinned `@agentclientprotocol/claude-agent-acp@0.117.1`, `antigravity`/`agy` via `agy acp` [Windows subscription only; Linux auth-blocked], `codex` via pinned `@agentclientprotocol/codex-acp@2.14.0` [pre-trusted Windows host hooks and `workspace-write` for local inference; `oneshot` fallback on headless Linux/untrusted `CODEX_HOME` per `bug--codex-acp-headless-gaps`], `kimi` if present, plus `deepseek`/`dsh`, `pi` [no ACP], `generic` on `oneshot` until ACP conformance fixtures exist).
  - Derive `ORCHESTRATOR_RUNTIMES`, `VALID_RUNTIMES`, `RUNNER_MAP`, `along config set --runtime` choices, and `service_config.preflight_runtime()` (checking `agy`, `opencode`, `npx`+`claude`, `npx`+`codex`, etc.) from `registry.py`.
  - Support explicit transport selection (`transport: "acp" | "oneshot"` in role/stage config and `--transport acp|oneshot` on `along orchestrate`) so one-shot runners remain selectable per runtime as a fallback (REQ-6).

### Step 5: Recorded NDJSON Conformance Replay Suite, Dashboard/Daemon Live Stream & Docs (REQ-3, REQ-7)
- **Files**: `tests/test_acp_conformance_replay.py` (new), `tests/fixtures/acp/<runtime>/*.ndjson`, `scripts/alongkit/daemon.py`, `dashboard/api/runs_api.py`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--cli-reference.md`.
- Build a hermetic fake stdio ACP replayer (`tests/test_acp_conformance_replay.py`) that feeds recorded NDJSON fixtures from `tests/fixtures/acp/{agy,opencode,claude,codex}/` into `AcpRunner` over real stdio pipes (zero network, zero installed agent binaries!) and asserts:
  - Handshake capabilities recorded;
  - Exact `RunEvent` sequence (`seq` 1..N, tool calls, compacted/streamed messages, token usage normalization, permission request -> escalation file -> response, cancel, and `session/resume`);
  - Stop-gate JSON-RPC `-32603` normalization (OpenCode fixture) and ledger session-key binding.
- Verify `RunnerDaemon` and dashboard SSE stream incremental `schema: 2` tool/message progress events during an active stage, and run an end-to-end smoke check with `along orchestrate --runtime antigravity` (`agy acp`).
- Update `docs/topic--multi-runtime-orchestration.md`, `docs/topic--agent-run-protocol.md`, and `docs/topic--cli-reference.md`; run `along kb-sync`.

## Verification Plan
- `python .along/scripts/test.py tests/test_run_event_schema.py tests/test_acp_client.py tests/test_acp_escalation.py tests/test_runtime_registry.py tests/test_acp_conformance_replay.py -q`
- `python .along/scripts/test.py tests/test_alongkit.py tests/test_config_cli.py tests/test_orchestrator.py tests/test_daemon.py -q`
- `pnpm --dir packages/dashboard-ui run typecheck` and `pnpm --dir packages/dashboard-ui run test` (if dashboard event types are touched)
- `python .along/scripts/test.py -q`
- `python scripts/along_kb_sync.py --check`, `along sanitize`, `along lint`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 versioned run event schema (`seq`, run/turn/item + orchestrator stages) | 1 |
| REQ-2 ACP client bridge (`initialize`, `session/new`, `prompt`, `cancel`, `load`/`resume`, capability handshake) | 2 |
| REQ-3 append-only transcript per run + live incremental event streaming to daemon/dashboard/Telegram | 1, 2, 5 |
| REQ-4 `session/request_permission` & questions routed via `ALONG_ESCALATION_DIR` fail-closed; non-bypass ACP modes | 2, 3 |
| REQ-5 pre-launch Along session key & run id correlation with hook ledger | 2 |
| REQ-6 rollout order from `spike--acp-runtime-hook-parity` + selectable one-shot fallback | 4 |
| REQ-7 hermetic NDJSON conformance replay tests per bridged runtime | 5 |
| REQ-8 single data-driven runtime registry (`ORCHESTRATOR_RUNTIMES`, runner map, `along config set`, preflight) | 4 |

## Risks & Edge Cases
- **`npx` cold-start latency & offline determinism on Windows/VPS**: Adapter commands (`claude-agent-acp`, `codex-acp`) invoked via `npx -y` can take 5-20s on cold cache and spawn nested `cmd.exe -> node.exe -> agent` trees on Windows. Registry preflight checks local binary / cached package first, handshake timeout is configurable separately from turn timeout, and `proc.kill_process_tree` kills the entire tree on cancel/timeout.
- **Core `ruamel.yaml`-only dependency budget**: Keeping `agent-client-protocol` in optional `[acp]` extra while implementing wire transport in stdlib preserves `test_alongkit.py` / `bootstrap.RUNTIME_DEPENDENCIES` invariants.
- **`session.unrecorded_files()` wrap blocker**: Any new file suffix under `.along/.session/<slug>/runs/` MUST be allowlisted in `session.unrecorded_files()` (Step 1), otherwise `along wrap` refuses to close orchestrated issues.
