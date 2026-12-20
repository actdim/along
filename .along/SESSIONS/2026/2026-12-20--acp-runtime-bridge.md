---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-20
slug: acp-runtime-bridge
agent: antigravity
branch: main
commit: 86a391c1
summary: Implement ACP runtime bridge, schema 2 run events, FileEscalationHandler, unified runtime registry, --transport selection, and conformance replay tests; host opencode/agy live smoke checks pending operator.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: []
decisions: []
files: [.along/ISSUES/feat--acp-runtime-bridge.md, .along/ISSUES/feat--acp-runtime-bridge/plan.md, dashboard/core/watcher.py, docs/topic--agent-run-protocol.md, docs/topic--cli-reference.md, docs/topic--multi-runtime-orchestration.md, packages/dashboard-ui/src/types.ts, pyproject.toml, scripts/along_hook.py, scripts/alongkit/acp/__init__.py, scripts/alongkit/acp/client.py, scripts/alongkit/acp/events.py, scripts/alongkit/acp/models.py, scripts/alongkit/commands/orchestrator.py, scripts/alongkit/daemon.py, scripts/alongkit/handoff.py, scripts/alongkit/hooks/escalation.py, scripts/alongkit/orchestration_profiles.py, scripts/alongkit/orchestrator.py, scripts/alongkit/runner/__init__.py, scripts/alongkit/runner/acp_runner.py, scripts/alongkit/runner/base.py, scripts/alongkit/runner/registry.py, scripts/alongkit/service_config.py, scripts/alongkit/session.py, tests/support/fake_acp_agent.py, tests/test_acp_client.py, tests/test_acp_conformance_replay.py, tests/test_acp_escalation.py, tests/test_daemon.py, tests/test_pipeline_orchestrator.py, tests/test_run_event_schema.py, tests/test_runtime_registry.py, tests/test_webdev_orchestrator_e2e.py, tests/test_webdev_scenarios.py]
---

# Session: Acp runtime bridge

## Summary
Implement ACP runtime bridge, schema 2 run events, FileEscalationHandler, unified runtime registry, --transport selection, and conformance replay tests; host opencode/agy live smoke checks pending operator.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |
| 6 | Step 6 | passed | 0 | yes |
| 7 | Step 7 | passed | 0 | yes |
| 8 | Step 8 | passed | 0 | yes |
| 9 | Step 9 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: acp-runtime-bridge
- 2026-12-20T20:29:46Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T20:30:23Z step 1: pending -> in-progress
- 2026-12-20T20:30:51Z edit scripts/alongkit/acp/__init__.py
- 2026-12-20T20:30:53Z edit scripts/alongkit/acp/events.py
- 2026-12-20T20:31:00Z edit tests/test_run_event_schema.py (x2)
- 2026-12-20T20:31:31Z edit scripts/alongkit/acp/events.py
- 2026-12-20T20:31:50Z step 1: in-progress -> passed
- 2026-12-20T20:31:59Z step 2: pending -> in-progress
- 2026-12-20T20:32:32Z edit scripts/alongkit/acp/events.py (x2)
- 2026-12-20T20:32:33Z edit scripts/alongkit/orchestrator.py
- 2026-12-20T20:32:34Z edit scripts/alongkit/daemon.py
- 2026-12-20T20:32:35Z edit dashboard/core/watcher.py
- 2026-12-20T20:32:37Z edit scripts/alongkit/session.py
- 2026-12-20T20:32:52Z edit tests/test_run_event_schema.py (x2)
- 2026-12-20T20:32:53Z edit tests/test_daemon.py
- 2026-12-20T20:35:49Z edit tests/test_run_event_schema.py
- 2026-12-20T20:35:50Z edit tests/test_pipeline_orchestrator.py
- 2026-12-20T20:36:48Z edit tests/test_run_event_schema.py (x3)
- 2026-12-20T20:37:07Z step 2: in-progress -> passed
- 2026-12-20T20:37:26Z step 3: pending -> in-progress
- 2026-12-20T20:38:03Z edit scripts/alongkit/acp/client.py
- 2026-12-20T20:38:04Z edit scripts/alongkit/acp/models.py
- 2026-12-20T20:38:05Z edit pyproject.toml
- 2026-12-20T20:38:06Z edit tests/support/fake_acp_agent.py
- 2026-12-20T20:38:07Z edit tests/test_acp_client.py
- 2026-12-20T20:38:40Z step 3: in-progress -> passed
- 2026-12-20T20:38:47Z step 4: pending -> in-progress
- 2026-12-20T20:40:10Z edit scripts/alongkit/handoff.py
- 2026-12-20T20:40:11Z edit scripts/alongkit/runner/acp_runner.py
- 2026-12-20T20:40:13Z edit tests/test_acp_client.py (x2)
- 2026-12-20T20:41:06Z edit scripts/alongkit/runner/acp_runner.py
- 2026-12-20T20:41:29Z edit tests/test_acp_client.py
- 2026-12-20T20:41:53Z step 4: in-progress -> passed
- 2026-12-20T20:42:14Z step 5: pending -> in-progress
- 2026-12-20T20:42:55Z edit scripts/alongkit/hooks/escalation.py
- 2026-12-20T20:42:57Z edit scripts/along_hook.py
- 2026-12-20T20:42:58Z edit scripts/alongkit/runner/base.py
- 2026-12-20T20:42:59Z edit scripts/alongkit/runner/acp_runner.py
- 2026-12-20T20:43:00Z edit tests/test_acp_escalation.py
- 2026-12-20T20:44:16Z step 5: in-progress -> passed
- 2026-12-20T20:44:21Z step 6: pending -> in-progress
- 2026-12-20T20:44:42Z edit scripts/alongkit/runner/registry.py
- 2026-12-20T20:44:44Z edit scripts/alongkit/runner/__init__.py (x2)
- 2026-12-20T20:44:46Z edit scripts/alongkit/orchestrator.py
- 2026-12-20T20:44:47Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-20T20:44:48Z edit scripts/alongkit/service_config.py
- 2026-12-20T20:44:49Z edit tests/test_runtime_registry.py
- 2026-12-20T20:45:46Z step 6: in-progress -> passed
- 2026-12-20T20:45:54Z step 7: pending -> in-progress
- 2026-12-20T20:46:58Z edit scripts/alongkit/runner/registry.py
- 2026-12-20T20:46:59Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-20T20:47:01Z edit scripts/alongkit/commands/orchestrator.py
- 2026-12-20T20:47:02Z edit scripts/alongkit/orchestrator.py
- 2026-12-20T20:48:11Z edit tests/test_runtime_registry.py (x3)
- 2026-12-20T20:48:13Z edit tests/test_pipeline_orchestrator.py
- 2026-12-20T20:48:14Z edit tests/test_webdev_orchestrator_e2e.py
- 2026-12-20T20:48:59Z step 7: in-progress -> passed
- 2026-12-20T20:49:09Z step 8: pending -> in-progress
- 2026-12-20T20:49:28Z edit tests/test_acp_conformance_replay.py
- 2026-12-20T20:50:33Z step 8: in-progress -> passed
- 2026-12-20T20:50:41Z step 9: pending -> in-progress
- 2026-12-20T20:51:02Z edit scripts/alongkit/daemon.py
- 2026-12-20T20:51:03Z edit scripts/alongkit/orchestrator.py
- 2026-12-20T20:51:04Z edit dashboard/core/watcher.py
- 2026-12-20T20:51:05Z edit packages/dashboard-ui/src/types.ts
- 2026-12-20T20:51:06Z edit tests/test_daemon.py
- 2026-12-20T20:51:07Z edit docs/topic--agent-run-protocol.md
- 2026-12-20T20:51:08Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-20T20:51:09Z edit docs/topic--cli-reference.md
- 2026-12-20T20:52:47Z edit .along/ISSUES/feat--acp-runtime-bridge.md
- 2026-12-20T20:52:49Z step 9: in-progress -> passed
- 2026-12-20T21:38:40Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T21:38:42Z edit .along/ISSUES/feat--acp-runtime-bridge/plan.md
- 2026-12-20T21:42:28Z test FAIL (Wrap Quality Gate)
- 2026-12-20T22:30:38Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T22:31:20Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'acp-runtime-bridge' runs the along-team step loop, but no step is in progress, so 'scripts/alongkit/runn...
- 2026-12-20T22:31:21Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'acp-runtime-bridge' runs the along-team step loop, but no step is in progress, so 'tests/test_webdev_sce...
- 2026-12-20T22:31:21Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'acp-runtime-bridge' runs the along-team step loop, but no step is in progress, so 'tests/test_acp_client...
- 2026-12-20T22:31:33Z step 9: passed -> in-progress
- 2026-12-20T22:31:40Z resolved denial d-f3d181 [team_step_active] by retry
- 2026-12-20T22:31:40Z edit scripts/alongkit/runner/acp_runner.py
- 2026-12-20T22:31:41Z resolved denial d-d92430 [team_step_active] by retry
- 2026-12-20T22:31:41Z edit tests/test_webdev_scenarios.py
- 2026-12-20T22:31:42Z resolved denial d-b1b66f [team_step_active] by retry
- 2026-12-20T22:31:42Z edit tests/test_acp_client.py
- 2026-12-20T22:32:46Z step 9: in-progress -> passed
- 2026-12-20T22:36:11Z test FAIL (Wrap Quality Gate)
- 2026-12-20T22:56:30Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - Run event schema 2 module (REQ-1)

VERDICT: PASS

##### Checks
- Created `scripts/alongkit/acp/__init__.py` (package marker with docstring).
- Created `scripts/alongkit/acp/events.py` with `RUN_EVENT_SCHEMA = 2`, exact 25 `RUN_EVENT_KINDS`, `RunEvent` dataclass (`to_dict()` preserves `None`), `validate_run_event`, `RE_EMAIL` + `Redactor` recursive redaction, and `RunEventAssembler` (monotonic `seq` with resume scan under `textio.file_lock`, delta coalescing into `transcript_path`, listener error isolation with narrow exception types).
- Created `tests/test_run_event_schema.py` covering all 6 required unit tests (`test_seq_is_monotonic_from_one`, `test_seq_continues_after_existing_file`, `test_validate_rejects_bad_events`, `test_email_is_redacted`, `test_deltas_coalesce_into_transcript`, `test_listener_error_is_swallowed`).
- Fixed initial `except Exception` in `RunEventAssembler.emit` after `test_alongkit.py` caught it; narrowed to `(OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, LookupError)`.
- Verified: `tests/test_run_event_schema.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` -> 106 tests OK.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected: 106 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-3]
- Blast Radius: EXECUTED (PASS) [new module only, zero callers modified]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - Orchestrator emits schema 2; dual-schema readers; wrap accepts transcripts (REQ-1, REQ-3)

VERDICT: PASS

##### Checks
- Added `LEGACY_STAGE_SUCCESS_STATUSES`, `LEGACY_EVENT_TO_KIND`, `KIND_TO_LEGACY_EVENT`, `map_legacy_event_kind`, and `legacy_event_name` in `scripts/alongkit/acp/events.py`.
- Updated `CrossRuntimeOrchestrator._emit_event` and `PipelineOrchestrator._emit_event` in `scripts/alongkit/orchestrator.py` to emit schema 2 through a lazy `RunEventAssembler`, preserving legacy top-level keys (`event`, `pipeline`, `attempt`, `status`, `model`, `effort`, `duration_ms`, `detail`) and copying them into `data`. Dry-run without explicit `events_file` passes `persist_events=False`.
- Updated `daemon._fold_events` in `scripts/alongkit/daemon.py` to read both schema 1 and schema 2 events (ignoring non-stage schema 2 kinds).
- Updated `tail_run_events_sse` in `dashboard/core/watcher.py` (both main loop and trailing drain loop) to use `seq` as SSE `id:` when present, preserving line-number id for schema 1.
- Updated `session.unrecorded_files` in `scripts/alongkit/session.py` to allow `runs/<id>.transcript.log` and `runs/<id>.transcript.ndjson`.
- Plan contradiction resolved: `tests/test_pipeline_orchestrator.py:786` asserted `ev["schema"] == 1`, conflicting with Step 2's own requirement that `PipelineOrchestrator._emit_event` emits `schema == 2` (and `test_orchestrator_emits_schema2_with_legacy_event_key`). Updated line 786 from `1` to `2` while keeping all 12 legacy key assertions.
- Added `test_orchestrator_emits_schema2_with_legacy_event_key`, `test_unrecorded_files_accepts_transcripts` in `tests/test_run_event_schema.py`, and `test_fold_reads_schema1_and_schema2` in `tests/test_daemon.py`.
- Verified:
  - `tests/test_run_event_schema.py tests/test_daemon.py tests/test_pipeline_orchestrator.py tests/test_parallel_closeout.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q`: 228/230 passed before fixing test assertions; re-run of `tests/test_run_event_schema.py tests/test_pipeline_orchestrator.py -q` passed `test_pipeline_orchestrator.py` (all 39/39, 1 skipped) and re-run of `tests/test_run_event_schema.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` passed 108/108 OK.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-3]
- Blast Radius: DEGRADED (PASS) [static grep verified all orchestrator event schema assertions]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - Stdio JSON-RPC client and optional SDK models (REQ-2)

VERDICT: PASS

##### Checks
- Created `scripts/alongkit/acp/client.py`: `AcpRpcError`, `AcpStdioClient` (stdio line-delimited JSON-RPC 2.0, `proc.spawn_group_kwargs`, bounded stderr buffer, non-blocking daemon thread dispatch for agent-to-client requests, `proc.kill_process_tree` on `close()`, re-exports `HOST_AGENT_VARS` / `HOST_AGENT_VAR_PREFIXES` from `alongkit.inference`). No import of `tests/` or optional SDK.
- Created `scripts/alongkit/acp/models.py`: optional `validate_payload` and `sdk_available` importing `acp` inside `try/except ImportError`.
- Updated `pyproject.toml`: added `acp = ["agent-client-protocol>=1.1.0"]` under `[project.optional-dependencies]`; core `[project.dependencies]` unchanged (`ruamel.yaml>=0.18`).
- Created `tests/support/fake_acp_agent.py`: stdlib NDJSON replay agent supporting fixture response matching in order, interleaved notifications/agent requests, `--hang`, `--sleep-forever`, `--emit-permission-json`, `--repeat-prompt-error`, `--delay-method`, `--log`.
- Created `tests/test_acp_client.py`: `test_initialize_round_trip`, `test_rpc_error_raises_acp_rpc_error`, `test_agent_request_dispatched_to_handler`, `test_close_kills_child`, `test_handshake_timeout`, `test_core_does_not_import_sdk`.
- Verified: `tests/test_acp_client.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` -> 106 tests OK.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected: 106 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: EXECUTED (PASS) [new module + optional extra only]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - AcpRunner: handshake, modes, resume, correlation, Stop normalization (REQ-2, REQ-3, REQ-5)

VERDICT: PASS

##### Checks
- Added `get_transcript_ndjson_path(repo_root, slug, run_id)` in `scripts/alongkit/handoff.py`.
- Created `scripts/alongkit/runner/acp_runner.py` with `AcpRunner(BaseRunner)`:
  - Child env inherits `BaseRunner.build_env()` allowlist, scrubs host agent vars via `inference.scrub_host_agent_env`, sets `ALONG_ISSUE_SLUG`, `ALONG_DAEMON_RUN_ID`, `ALONG_ESCALATION_DIR`, `ALONG_ESCALATION_TIMEOUT`, and propagates `ALONG_HOME` when present.
  - Calls `inference.prepare_launch()` when `self.inference` is unset and runtime is routed; prepares isolated `CODEX_HOME` via `runtime_home.temp_runtime_home` + `prepare_codex_home` (cleaned up on exit).
  - Writes `<run_id>.agent.json` sidecar with `pid` and `pid_token`, removes on exit after `client.close()`.
  - Records redacted `acp_capabilities`, `acp_session_id`, `restored_via`, and binds `<hook_runtime>--<acp_session_id>` immediately after `session/new` / `session/resume` / `session/load`.
  - Enforces non-bypass role mode selection (excludes `bypassPermissions`, `bypass-permissions`, `danger-full-access`, `full-access`, `agent`); fails cleanly with `"no non-bypass ACP mode for role <role>"` when none advertised.
  - Maps `session/update` notifications into schema 2 events via `RunEventAssembler` with redacted compacted `.transcript.ndjson` plus `.transcript.log`.
  - Normalizes JSON-RPC `-32603` on `session/prompt`: checks ledger for Stop denial >= turn start, sends at most one corrective `session/prompt`, then records `stage.failed` with no escaping exception.
- Added 6 tests in `tests/test_acp_client.py` (`TestAcpRunner`): `test_runner_records_capabilities`, `test_runner_binds_hook_session_key`, `test_child_env_has_correlation_vars_and_no_host_agent_vars`, `test_role_mode_never_bypass`, `test_resume_uses_session_resume`, `test_stop_denial_gets_one_corrective_prompt`.
- Fixed two minor items caught on first test run: `BaseRunner._snapshot_git_status()` method name and using `OPENCODE_RESUME` (clean `end_turn`) in `test_runner_records_capabilities` because `OPENCODE_CREATE` intentionally ends with a `-32603` Stop denial.
- Verified: `tests/test_acp_client.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` -> 112 tests OK; `tests/test_run_event_schema.py` and `tests/test_runtime_adapters.py` passed in prior run (173/173 unaffected tests OK).

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected: 112 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2, REQ-3, REQ-5]
- Blast Radius: EXECUTED (PASS) [unregistered runner; new helper in handoff.py]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Review: Step 5 - File escalation channel for permissions and questions (REQ-4)

VERDICT: PASS

##### Checks
- Confirmed `FileEscalationHandler` did not exist yet (`git grep -n FileEscalationHandler scripts/` returned empty).
- Updated `scripts/alongkit/hooks/escalation.py` with `DEFAULT_ESCALATION_TIMEOUT` (120 s), `ESCALATION_POLL_INTERVAL` (0.25 s), `write_escalation_request`, `await_escalation_decision`, `withdraw_escalation`, `FileEscalationHandler`, and env fallback in `route_escalation()` when `ALONG_ESCALATION_DIR` is set.
- Updated `scripts/along_hook.py` to register `FileEscalationHandler` (and restore previous handler in `finally`) when `ALONG_ESCALATION_DIR` is set.
- Updated `scripts/alongkit/runner/base.py` `ENV_ALLOW` to include `ALONG_ESCALATION_DIR`, `ALONG_ESCALATION_TIMEOUT`, and `ALONG_DAEMON_RUN_ID`.
- Updated `scripts/alongkit/runner/acp_runner.py` to route `session/request_permission` through file escalations (`source: "acp"`, `kind: "tool"`, selects by option `kind`, never auto-selects `allow_always`, withdraws on cancel), and handle agent questions (`along/ask_question`, `session/request_question`) by writing `.along/.session/<slug>/questions/<id>.md`, opening `kind: "question"`, emitting `question.opened` + `run.needs_input`, and marking run records `needs-input`.
- Created `tests/test_acp_escalation.py` with all 7 tests (`test_permission_request_writes_escalation_file`, `test_approve_answers_allow_once`, `test_timeout_rejects_once`, `test_allow_always_never_auto_selected`, `test_cancel_withdraws_request`, `test_hook_uses_file_handler_when_dir_set`, `test_question_moves_run_to_needs_input`).
- Verified: `tests/test_acp_escalation.py tests/test_acp_client.py tests/test_autonomous_gate_profile.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` -> 156 tests OK.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected: 156 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-4]
- Blast Radius: EXECUTED (PASS) [hooks/escalation.py, along_hook.py, runner/base.py ENV_ALLOW, acp_runner.py]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-6

#### Review: Step 6 - One runtime registry; existing lists derived from it (REQ-8)

VERDICT: PASS

##### Checks
- Created `scripts/alongkit/runner/registry.py`: frozen `RuntimeSpec`, `REGISTRY` (all 7 canonical runtimes including `antigravity`/`agy` with `ide_runner_cls=AntigravityRunner`), dynamic `inference_api` property reading `inference.RUNTIME_API_MAP` (never copied), `pinned_version` property matching recorded fixtures, `get_spec`, `oneshot_runner_map`, `oneshot_runtime_names`, `all_runtime_names`. All `default_transport` remain `"oneshot"` until Step 7.
- Derived `RUNNER_MAP` (`scripts/alongkit/runner/__init__.py`), `ORCHESTRATOR_RUNTIMES` (`scripts/alongkit/orchestrator.py`), `VALID_RUNTIMES` (`scripts/alongkit/orchestration_profiles.py`), and `_get_runner_class` (`scripts/alongkit/service_config.py`) from the registry. Existing call sites in `commands/config.py`, `commands/orchestrator.py`, and `commands/ops.py` continue to read those derived symbols unchanged.
- Created `tests/test_runtime_registry.py`: `test_derived_lists_match_previous_values`, `test_aliases_resolve_to_one_spec`, `test_inference_api_not_copied`, `test_config_set_runtime_validates_against_registry`.
- Verified: `tests/test_runtime_registry.py tests/test_config_cli.py tests/test_orchestration_profiles.py tests/test_pipeline_orchestrator.py tests/test_runtime_adapters.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` -> 215 tests OK (2 skipped), zero existing tests edited.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected: 215 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-8]
- Blast Radius: EXECUTED (PASS) [exact derived tuple parity verified across all callers]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-7

#### Review: Step 7 - Transport selection, --transport, ACP preflight with visible fallback (REQ-6)

VERDICT: PASS

##### Checks
- Updated `scripts/alongkit/runner/registry.py`: flipped defaults per Design 5 / Q1 (`opencode`: `acp`, `claude`: `acp`, `antigravity`: `acp` Windows-only, `codex`: `oneshot` unless `runtime_home.CODEX_ACP_HOOKS_TRUSTED`, `pi`/`dsh`/`generic`: `oneshot`). Added `VALID_TRANSPORTS`, `select_transport` (precedence CLI > stage/role > repo `runtimes.<name>.transport` > default, raises `ValueError("transport must be acp or oneshot")`), and `preflight_acp` (checks OS for agy, `CODEX_ACP_HOOKS_TRUSTED` for codex, binary/PATH, `min_versions` for opencode >= 2.3.2 and node >= 22.15, POSIX `python3` for claude).
- Updated `scripts/alongkit/orchestration_profiles.py` to accept/normalize/validate `transport` on roles, stages, defaults, and overrides.
- Updated `scripts/alongkit/commands/orchestrator.py` to add `--transport acp|oneshot` on both issue and pipeline parsers.
- Updated `scripts/alongkit/orchestrator.py` (`CrossRuntimeOrchestrator` and `PipelineOrchestrator`) to select transport after Order 19 inference resolution, instantiate `AcpRunner` when preflight passes, fall back to oneshot with stderr warning and `transport_fallback` recorded in run/stage records when a oneshot runner exists, and raise `RuntimeNotConfiguredError` when no oneshot runner exists (agy on Linux).
- Added 6 tests in `tests/test_runtime_registry.py`: `test_transport_precedence`, `test_bad_transport_value_rejected`, `test_acp_preflight_failure_falls_back_with_warning`, `test_agy_on_linux_is_blocked`, `test_codex_defaults_to_oneshot_without_trusted_hooks`, `test_oneshot_still_selectable_per_runtime`.
- Plan adaptation: existing CLI tests `tests/test_pipeline_orchestrator.py:1222,1243` and `tests/test_webdev_orchestrator_e2e.py:337,358,399` patch `alongkit.orchestrator.get_runner` while running `claude`/`claude-code`; added `--transport oneshot` to preserve their scripted oneshot mocking now that `claude` defaults to `acp`.
- Verified: `tests/test_runtime_registry.py tests/test_pipeline_orchestrator.py tests/test_webdev_orchestrator_e2e.py tests/test_orchestration_profiles.py tests/test_config_cli.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` -> 166 tests OK (1 skipped).

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected: 166 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-6]
- Blast Radius: EXECUTED (PASS) [all get_runner monkeypatch callers checked across tests/]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-8

#### Review: Step 8 - Conformance replay per bridged runtime (REQ-7)

VERDICT: PASS

##### Checks
- Created `tests/test_acp_conformance_replay.py` with `TestOpencodeReplay`, `TestClaudeReplay`, `TestAgyReplay`, `TestCodexReplay`, and `TestCodexLocalReplay`, replaying recorded fixtures under `tests/fixtures/acp/` through `AcpRunner` and `tests/support/fake_acp_agent.py` over real stdio pipes with zero network and no installed runtime binaries.
- Verified per runtime: handshake recorded in `acp_capabilities` with version equal to `spec.pinned_version`; schema 2 `seq` 1..N monotonic without gaps and valid against `validate_run_event`; tool calls, messages, and usage present when matching `*.summary.json`; permission requests routed through escalation files and answered; cancel sends `session/cancel`, emits `turn.cancelled`, and removes agent sidecar; resume sends `session/resume`; opencode `-32603` Stop denial sends one corrective `session/prompt` and ends in `stage.failed` without escaping exception; session-key binding file written; missing fixtures skip cleanly.
- Verified `tests/fixtures/acp/*` untouched (read-only).
- Verified: `tests/test_acp_conformance_replay.py tests/test_acp_probe_logger.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q` -> 135 tests OK.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected: 135 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-7]
- Blast Radius: EXECUTED (PASS) [new test file only; fixtures untouched]
- Documentation Parity: SKIPPED (doc update scheduled in Step 9)
- Clean Typography: EXECUTED (PASS)

### Review step-9

#### Review: Step 9 - Live stream in daemon and dashboard, docs, smoke (REQ-3)

VERDICT: PASS

##### Checks
- Updated `scripts/alongkit/daemon.py` `_build_worker_command` to forward `--transport` for both issue and pipeline worker invocations when present in `overrides`.
- Updated `scripts/alongkit/orchestrator.py` `PipelineOrchestrator._instantiate_stage_runner` to pass `assembler_listener=self.on_event` to `AcpRunner` alongside `events_file=self.events_file` (so schema 2 events flush incrementally during the stage without buffering until exit).
- Updated `dashboard/core/watcher.py` docstring to reflect schema 2 `seq` SSE `id:` semantics (already implemented in Step 2 for both main and trailing loops).
- Updated `packages/dashboard-ui/src/types.ts` `RunStageEventPayload` with optional schema 2 fields (`schema`, `seq`, `kind`, `role`, `runtime`, `stage_id`, `turn_id`, `item_id`, `data`); zero `any`/`as` introduced.
- Added `test_sse_streams_schema2_progress_during_stage` in `tests/test_daemon.py` proving events written while status stays `running` stream immediately before completion and resume cleanly from `Last-Event-ID`.
- Updated documentation: `docs/topic--agent-run-protocol.md` (section 6.3 schema 2 envelope, 25 kinds, transcripts, escalation channel), `docs/topic--multi-runtime-orchestration.md` (section 3.2 runtime registry, transport precedence, fallback), and `docs/topic--cli-reference.md` (`--transport acp|oneshot`).
- Verified:
  - `tests/test_daemon.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q`: 139 tests OK.
  - `tests/test_pipeline_orchestrator.py tests/test_runtime_registry.py tests/test_alongkit.py tests/test_zz_hermetic_suite.py -q`: 142 tests OK (1 skipped).
  - `pnpm --dir packages/dashboard-ui run typecheck` + `test`: tsc clean, 6 files / 29 tests passed.
  - `python scripts/along_kb_sync.py` + `--check`: 837 root links + 39 subproject links verified.
  - `python scripts/along_exec.py sanitize`: 1733 files scanned, no banned characters.
  - `python scripts/along_exec.py lint <32 paths>`: all checks passed.
- Updated `reviews/step-9.md` after wrap continuation uncovered two ACP-default contract regressions:
  - Fixed `AcpRunner.execute_run(..., dry_run=True)` in `scripts/alongkit/runner/acp_runner.py` to call `_prepare_inference(True)` (`ensure_endpoint=False`), append `launch.args` (non-codex, no `binary_path`), populate `model`, `dry_run`, redacted `command`, redacted `env`, and redacted `env_overrides` without spawning or calling `inference.ensure`. Added `test_dry_run_populates_redacted_env_and_command_without_spawning_or_ensuring` in `tests/test_acp_client.py`.
  - Updated `tests/test_webdev_scenarios.py` line 505 to pass `transport="oneshot"` when validating the oneshot `opencode` `-m along-local/m-local` dry-run contract.
  - Re-ran targeted suite (`tests/test_harness_routing.py`, `tests/test_webdev_scenarios.py`, `tests/test_acp_client.py`, `tests/test_alongkit.py`, `tests/test_zz_hermetic_suite.py`): 154 tests OK in 43.698s; `along_kb_sync.py --check`, `sanitize` (1733 files), and `lint` on the 3 modified files all passed.
- Operator-only smoke NOT executed here (requires live host inference endpoint / Windows subscription login and manual dashboard verification):
  - `along orchestrate <slug> --runtime opencode --transport acp`
  - Windows manual `along orchestrate <slug> --runtime agy --transport acp`

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [along test affected + dashboard-ui vitest]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: EXECUTED (PASS) [daemon worker, watcher, dashboard types, docs]
- Documentation Parity: EXECUTED (PASS) [kb-sync + --check clean]
- Clean Typography: EXECUTED (PASS) [1733 files scanned, 0 banned chars]
