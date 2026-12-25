---
protocol: along
slug: agent-run-protocol
title: Agent Run Protocol (ARP/AEP) & OpenTelemetry Engine
type: architecture
created: 2026-09-25
updated: 2026-12-25
tags: [telemetry, opentelemetry, openinference, tracing, arp, aep, redactor, offloader, spool]
sources:
  - path: scripts/alongkit/telemetry/models.py
  - path: scripts/alongkit/telemetry/conventions.py
  - path: scripts/alongkit/telemetry/redactor.py
  - path: scripts/alongkit/telemetry/offloader.py
  - path: scripts/alongkit/telemetry/spool.py
  - path: scripts/alongkit/telemetry/otlp.py
  - path: scripts/alongkit/telemetry/tracer.py
  - path: scripts/alongkit/runner/stream.py
  - path: scripts/alongkit/runner/antigravity.py
  - path: scripts/alongkit/proc.py
  - path: scripts/along_exec.py
---

# Agent Run Protocol (ARP/AEP) & OpenTelemetry Engine

## 1. System Topology & Architecture Overview

The Along Agent Run Protocol (ARP), also referred to as the Agent Execution Protocol (AEP), defines a standardized observability, telemetry, and execution tracking engine for autonomous agent workflows. Modern AI agent operations execute non-deterministic cycles of LLM inference, multi-step chain reasoning, external tool usage, and subprocess execution. Without rigorous runtime tracing, debugging multi-agent swarms, identifying token bottlenecks, and investigating protocol violations becomes intractable.

The ARP engine bridges semantic OpenInference standards and OpenTelemetry (OTel) GenAI semantic conventions into Along. It provides real-time, vendor-neutral telemetry with local disk buffering and offline survivability, implemented entirely within Along Core using only the Python standard library (no third-party OpenTelemetry SDK dependencies required).

```text
+-----------------------------------------------------------------------------------+
|                            Along Agent Runtime (Harness)                          |
|                                                                                   |
|  +-----------------------------------------------------------------------------+  |
|  |                        Root Span: SpanKind.AGENT                            |  |
|  |    along.run.id, along.issue.slug, along.agent.name, along.observability    |  |
|  +-----------------------------------------------------------------------------+  |
|          |                                              |                         |
|          v                                              v                         |
|  +-----------------------------+              +--------------------------------+  |
|  |    SpanKind.CHAIN (Step)    |              |     SpanKind.TOOL (Execution)  |  |
|  |   turn_seq, phase, retries  |              |    tool.name, process.cmd      |  |
|  +-----------------------------+              +--------------------------------+  |
|          |                                              |                         |
|          v                                              v                         |
|  +-----------------------------+              +--------------------------------+  |
|  |     SpanKind.LLM (Model)    |              |    Subprocess: run_capture     |  |
|  |   gen_ai.usage, prompt/resp |              |   pid, exit_code, stdout/err   |  |
|  +-----------------------------+              +--------------------------------+  |
+-----------------------------------------------------------------------------------+
                                         |
                       +-----------------+-----------------+
                       |                                   |
                       v                                   v
        +-----------------------------+     +-----------------------------+
        |     Sensitive Data Scrub    |     |      Payload Offloading     |
        |        class Redactor       |     |   class ArtifactOffloader   |
        |  API keys, tokens, paths    |     |   >10 KB or >50 lines to    |
        +-----------------------------+     |  .along/artifacts/<run_id>/ |
                       |                    +-----------------------------+
                       +-----------------+-----------------+
                                         |
                                         v
                         +-------------------------------+
                         |     Export & Failover Engine  |
                         |      class OTLPExporter       |
                         +-------------------------------+
                                         |
                    +--------------------+--------------------+
                    | (HTTP 2xx Success)                      | (Connection Error / Timeout)
                    v                                         v
     +-----------------------------+          +-----------------------------------+
     |   OTel / OTLP Collector     |          |  Local Write-Ahead Log (WAL)      |
     |   http://localhost:4318     |          |  class Spooler                    |
     |   /v1/traces                |          |  .along/telemetry/spool/<run>.wal |
     +-----------------------------+          +-----------------------------------+
                                                              |
                                                              | along telemetry flush
                                                              v
                                              +-----------------------------------+
                                              | Flushed to Collector on Reconnect |
                                              +-----------------------------------+
```

Telemetry is instrumented non-intrusively across the core Along architecture:
- Session Blackboards and Agent Lifecycle: Tracks execution turns, plan revisions, and autonomous task completions.
- Subprocess Execution via `run_capture`: Captures terminal process invocations, exit codes, process IDs, and outputs.
- Declarative Gate Enforcements: Hooks report gate validations directly into active spans.
- Offline-First Durability: Telemetry never disrupts agent runs if the network is absent or the OTel collector is offline.

---

## 2. Core Components & Span Hierarchy

The telemetry architecture centers on six core modules under `scripts/alongkit/telemetry/`:

### 2.1 Span Taxonomy & Semantic Hierarchy (`SpanKind`)
The engine categorizes execution scopes into four distinct `SpanKind` classifications:
1. `SpanKind.AGENT`: The root span representing the end-to-end agent run. Carries run metadata including `along.run.id`, `along.issue.slug`, `along.agent.name`, and `along.observability.level`.
2. `SpanKind.CHAIN`: Represents sequential reasoning chains, workflow steps, or multi-turn loops. Carries turn sequences (`along.turn.seq`), step titles (`along.turn.title`), phases (`along.turn.phase`), and retry counters (`along.turn.retries`).
3. `SpanKind.TOOL`: Encompasses external tool executions, file system operations, and shell executions. Carries `tool.name`, `tool.parameters`, and process execution details.
4. `SpanKind.LLM`: Encapsulates prompt evaluations, model inference calls, and token generation. Carries OpenInference model metadata (`llm.model_name`), standard OTel GenAI system identifiers (`gen_ai.system`), and token usage counters (`gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`).

### 2.2 Trace Coordinator (`Tracer`)
`Tracer` coordinates trace context across nested execution scopes. It manages:
- 128-bit W3C-compliant Trace IDs (`trace_id` as a 32-character hexadecimal string) and 64-bit Span IDs (`span_id` as a 16-character hexadecimal string).
- Stack-based active span scoping via `start_span(...)`, context managers, and `end_span(...)`.
- Automatic linkage of child spans to their `parent_span_id`.
- Global ambient registration via `Tracer.set_active(tracer)` and `Tracer.get_active()`, allowing detached subroutines such as subprocess execution to attach telemetry to active turns without manual dependency plumbing.

### 2.3 Secret Redactor (`Redactor`)
Prior to buffering or exporting any span attributes, span events, or payload text, `Redactor` scrubs confidential credentials:
- Private Cryptographic Keys: Scans for PEM blocks (`-----BEGIN RSA/EC/OPENSSH/DSA PRIVATE KEY-----`) and replaces them with `[REDACTED_PRIVATE_KEY]`.
- Anthropic API Keys: Detects `sk-ant-(api03-)?...` keys and replaces them with `sk-ant-[REDACTED]`.
- OpenAI API Keys: Detects `sk-...` and `sk-proj-...` keys and replaces them with `sk-[REDACTED]`.
- Key boundary: both `sk-` patterns live in `alongkit/secret_patterns.py`, shared with the diagnostics redactor (`along feedback`). A key must not follow a word character, `<word>-` or `<word>--`, so issue slugs where `sk` is a word or a word ending (`bug--sk-key-handling-...`, `task--...`, `desk-...`) stay intact; keys at line start or after whitespace, `=`, `:`, quotes, `/`, `(` or a bare `--` are redacted. A key glued to a word by hyphens (`token-sk-...`) is not.
- GitHub Access Tokens: Detects `ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`, and fine-grained `github_pat_` tokens, replacing them with `[REDACTED_GITHUB_TOKEN]`.
- AWS Access Keys: Detects `AKIA...` and `ASIA...` 20-character keys, replacing them with `[REDACTED_AWS_KEY]`.
- Bearer Authorization Headers: Detects `Bearer <token>` HTTP headers and masks values.
- Generic Password & Secret Assignments: Matches `api_key = "..."`, `password: "..."`, and `client_secret: "..."`, masking the literal values.
- Home Directory Paths: Normalizes absolute user directory paths across Windows (`C:\Users\<user>`), macOS (`/Users/<user>`), and Linux (`/home/<user>`) to prevent leaking local developer usernames.

### 2.4 Artifact Offloader (`ArtifactOffloader`)
Large terminal outputs, build logs, and multi-megabyte tool payloads degrade OTel collector performance and exceed message limits. The `ArtifactOffloader` applies deterministic size threshold rules:
- Offload Trigger: Any text payload exceeding 10 KB (10,240 bytes) OR exceeding 50 lines of text.
- Storage Location: Persisted atomically under `.along/artifacts/<run_id>/<sha256>.<ext>`.
- Truncated Inline Preview: The span attribute retains a 20-line, 1,000-character preview ending with an explicit reference marker: `... [Output offloaded to .along/artifacts/<run_id>/<sha256>.<ext> (<bytes> bytes, <lines> lines)]`.
- Metadata Annotation: Generates an `ArtifactRef` data structure recording the file path, SHA-256 digest, exact byte count, line count, and MIME type.
- Distilled Observations: When a command runs through `proc.run_capture(distill=True)`, `Tracer.record_command_result(observation=...)` sets the span output to the distilled observation (`alongkit.distill`, at most 50 lines / 2 KB) and force-offloads the raw stdout and stderr to the artifact whatever their size (`maybe_offload(force=True)`). The active execution span stays small, and the raw text remains reachable through `along.artifact.ref`.

### 2.5 Fail-Open Write-Ahead Log Spooler (`Spooler`)
If network export fails or the OTel collector endpoint is unreachable, the engine never crashes or interrupts agent workflows:
- Disk WAL Spool: Records spans immediately as newline-delimited JSON (JSON lines) into `.along/telemetry/spool/<run_id>.wal`.
- Durability: Flushes and executes `os.fsync` after writing each span line.
- Out of git: spans carry commands, paths and attributes, so `.along/telemetry/` ignores itself (a `*` `.gitignore` written by `repo.ensure_telemetry_dir` before the first WAL line and by `along init`), and the `untracked_exports` commit gate refuses any staged path under it ([bug--telemetry-spool-not-gitignored]).
- Re-read & Clearance: Supports atomic extraction (`read_spool()`) and safe deletion (`clear()`) once exported.

### 2.6 OTLP Exporter (`OTLPExporter`)
`OTLPExporter` formats spans into the official OpenTelemetry `v1/traces` JSON schema via `build_otlp_payload(...)` and transmits batches via HTTP POST:
- Default Endpoint: `http://localhost:4318/v1/traces`.
- Fallback & Spooling: If an HTTP connection error or timeout occurs, `OTLPExporter` automatically offloads the failed batch to the local `Spooler`.
- Deferred Flushing: Provides `flush_spool(...)` to replay stored WAL records once connectivity resumes.

---

## 3. Data Flow & Telemetry Execution Workflows

Telemetry generation flows hierarchically throughout an agent session:

```text
Agent Harness           Tracer / Stack             Redactor / Offloader         OTLP / Spooler
     |                         |                            |                          |
     |--- start_run() -------->|                            |                          |
     |                         |-- create AGENT span ------>|                          |
     |                         |<-- sanitized root span ----|                          |
     |                         |                                                       |
     |--- step / turn -------->|                                                       |
     |                         |-- create CHAIN span ------>|                          |
     |                         |<-- sanitized turn span ----|                          |
     |                         |                                                       |
     |--- run_capture(cmd) --->|                                                       |
     |        |                |-- create TOOL span ------->|                          |
     |        v                |                            |-- maybe_offload() ------>| (if >10KB / >50 lines)
     |    subprocess.Popen     |                            |   write to .along/art..  |
     |    proc.communicate()   |                            |<-- preview + ArtifactRef |
     |        |                |-- record_command_result -->|                          |
     |        |                |                            |-- sanitize_text() ------>|
     |        |<---------------|                            |<-- clean stdout/stderr --|
     |                         |                                                       |
     |--- end_span() --------->|                                                       |
     |                         |-- buffer span -------------+                          |
     |                         |                            |                          |
     |--- end_run() ---------->|                            |                          |
     |                         |-- flush_buffered_spans --->+------------------------->|
     |                         |                                                       |-- HTTP POST to OTLP
     |                         |                                                       |   (on fail: write WAL)
```

### 3.1 Subprocess Telemetry Integration (`proc.run_capture`)
All text-capturing subprocess calls in Along execute via `alongkit.proc.run_capture`. Telemetry is linked automatically:
1. Active Tracer Discovery: When `run_capture` is invoked, it queries `Tracer.get_active()`. If an active tracer and span exist, subprocess execution attaches directly to that span context.
2. Timeouts: `run_capture` does not judge commands (there is no circuit breaker, `debt--gate-simplification`). A process that exceeds its `timeout` is reported as a failed result (`timed out after <n>s`); runner timeouts handle hangs.
3. Execution Metrics: On process completion, `run_capture` captures process ID (`process.pid`), complete command line (`process.command_line`), and process return code (`process.exit.code`).
4. Output Scrubbing & Offloading: The command stdout and stderr are scrubbed through `Redactor.sanitize_text(...)`. If the output exceeds 10 KB or 50 lines, `ArtifactOffloader` saves the raw stream to `.along/artifacts/<run_id>/` and returns a truncated preview with the artifact digest.

---

## 4. Invariants, Failure Modes & Redaction Guarantees

The telemetry subsystem adheres to four non-negotiable architectural guarantees:

### 4.1 Fail-Open Telemetry Invariance
Telemetry is strictly auxiliary. An agent run MUST NEVER fail due to telemetry network failures, collector downtime, disk serialization errors, or OTel schema changes:
- Network Outages: When HTTP requests to the collector fail or time out, spans are routed to `.along/telemetry/spool/<run_id>.wal`.
- Spool Failures: If disk write permissions fail, exceptions are suppressed, and the primary agent execution proceeds unaffected.
- Zero Execution Blocking: Telemetry calls utilize non-blocking routines or strict timeouts (default exporter timeout: 3.0s, connectivity probe timeout: 1.5s).

### 4.2 Credential Redaction Invariance
Under no circumstances may plaintext API tokens or developer credentials appear in exported OTel payloads, local WAL logs, or offloaded artifacts. Redaction rules are evaluated in deterministic precedence (e.g. `sk-ant-` evaluated before generic `sk-` tokens) to ensure complete masking.

### 4.3 Clean ASCII Storage Standard
All emitted JSON files, WAL records, artifacts, and documentation follow strict Clean ASCII encoding:
- Prohibited Characters: Unicode em-dashes, typographic curly quotes, unicode ellipses, non-breaking spaces, and BOM markers are strictly barred.
- Deterministic Serialization: `json.dumps(..., ensure_ascii=True)` guarantees transport compatibility across heterogeneous platforms and terminals.

### 4.4 Idempotent Spool Flushes
Flushing buffered WAL logs is atomic:
- Span payloads are transmitted to the OTLP collector.
- Upon receiving HTTP 2xx confirmation from the endpoint, the corresponding `.wal` files are cleared.
- If export fails, the WAL files remain intact on disk, allowing subsequent retry via `along telemetry flush`.

---

## 5. CLI Reference & Telemetry Administration

Along provides dedicated administrative CLI subcommands under `along telemetry`:

### 5.1 Telemetry Status (`along telemetry status`)
Inspects the local telemetry buffer, pending WAL spool files, and collector connectivity:

```bash
along telemetry status [--json] [--endpoint <url>]
```

Parameters and behavior:
- `--json`: Emits structured machine-readable JSON containing `wal_count`, `total_bytes`, `endpoint`, `connected`, `auth_ok`, `endpoint_status`, and `wal_files`.
- `--endpoint <url>`: Overrides the target OTLP endpoint to test. Otherwise: `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` (verbatim), `ALONG_TELEMETRY_ENDPOINT`, then the exporter's own resolution: `OTEL_EXPORTER_OTLP_ENDPOINT` as a base URL plus `/v1/traces`, `ALONG_OPENOBSERVE_ENDPOINT`, the repo `telemetry:` config, or `http://localhost:4318/v1/traces`. Variables are read from the shell, then `.along/.env`, then `~/.along/.env`.
- Connectivity Probe: Sends an empty OTLP test payload with the resolved headers (`OTEL_EXPORTER_OTLP_HEADERS`, OpenObserve credentials) and a fast 1.5s timeout. HTTP 401/403 is shown as `authentication rejected` and `auth_ok: false`; other HTTP answers count as connected.

Terminal output example:
```text
Along Telemetry Status:
  Endpoint:      http://localhost:4318/v1/traces [unreachable (timed out)]
  Spool Dir:     /path/to/repo/.along/telemetry/spool
  Pending WALs:  2 file(s)
  Spooled Size:  4820 bytes
  WAL Files:
    - 372d529afe5e4c5392e396b08d799b5a.wal (2410 bytes)
    - 8a91b2c3d4e5f60718293a4b5c6d7e8f.wal (2410 bytes)
```

JSON output example:
```json
{
  "wal_count": 2,
  "total_bytes": 4820,
  "endpoint": "http://localhost:4318/v1/traces",
  "connected": false,
  "auth_ok": false,
  "endpoint_status": "timed out",
  "spool_dir": "/path/to/repo/.along/telemetry/spool",
  "wal_files": [
    {
      "name": "372d529afe5e4c5392e396b08d799b5a.wal",
      "size_bytes": 2410
    },
    {
      "name": "8a91b2c3d4e5f60718293a4b5c6d7e8f.wal",
      "size_bytes": 2410
    }
  ]
}
```

### 5.2 Telemetry Flush (`along telemetry flush`)
Replays and exports all spooled spans to the active OTLP collector:

```bash
along telemetry flush [--endpoint <url>]
```

Parameters and behavior:
- `--endpoint <url>`: Overrides the target endpoint.
- Reads all `.wal` files under `.along/telemetry/spool/`.
- Transmits spans via `OTLPExporter(endpoint=...)`.
- On HTTP 2xx success: Clears the flushed `.wal` files and prints the total number of flushed spans.
- On network failure: Retains the WAL files on disk, reports the error to `stderr`, and exits with code 1.

## 6. Agent Runtime Runners & Antigravity Supervisor

Along provides supervised process launchers for native AI agent environments under `alongkit.runner`.

### 6.1 Antigravity Runtime Runner (`along run antigravity`)

The Antigravity runner (`alongkit.runner.antigravity.AntigravityRunner`) supervises Google Antigravity processes, enforcing workspace containment, active issue binding, and dual-channel telemetry.

```bash
along run antigravity [--dry-run] [-i|--issue <slug>] [--run-id <id>] [-e|--endpoint <url>] [-b|--binary <path>] [-- <agent-args...>]
along run agy [--dry-run] [-i|--issue <slug>] [--run-id <id>] [-e|--endpoint <url>] [-b|--binary <path>] [-- <agent-args...>]
```

#### Dual-Channel Observability Model
1. **Hook Channel (`antigravity_hook`)**: The lifecycle gate hook (`along_hook.py --runtime antigravity`) intercepts `PreToolUse` and `PostToolUse` events from the Antigravity IDE. The hook is a child process of the runtime and never sees the orchestrator's tracer: in an orchestrated run (`ALONG_RUN_ID` set) it writes one `tool` record per allowed `PreToolUse` / `PostToolUse` to the bound session's ledger (`events.jsonl`: `tool`, `phase`, `runtime`, `decision`, `run_id`, and `exit_code` / `duration_ms` when the payload's `toolResult` carries them), and the ledger exporter projects those records to spans through `conventions.ledger_event_attributes` (ADR-2026-10-05--session-event-ledger-feeds-telemetry). Read-only calls the hook preflight answers before the gates load get no record ([bug--hook-otel-export-noop]).
2. **Stream Channel (`stdout_stream`)**: The `ChunkedStreamSupervisor` captures child process stdout and stderr in binary mode, chunking output at 200 ms or 64 KB boundaries into `SpanEvent` records, while simultaneously teeing to the console and persisting logs to `.along/artifacts/<run_id>/stdout.log` and `stderr.log`.

#### Environment Variable Contract
When spawning the Antigravity runtime, the supervisor injects the following context variables:
- `ALONG_RUN_ID`: Unique hexadecimal run ID (32 chars) linking all spans and artifacts.
- `ALONG_ISSUE_SLUG`: Active issue key bound to the session (enforces `require-active-issue` gate).
- `ALONG_REPO_ROOT`: Absolute path to repository root, enforcing workspace containment.
- `ALONG_OBSERVABILITY_LEVEL`: Set to `complete` for full dual-channel tracing.
- `ALONG_OBSERVABILITY_SOURCES`: Set to `antigravity_hook,stdout_stream`.
- `ALONG_OTEL_ENDPOINT`: Optional OTLP trace collector endpoint.
- `PYTHONIOENCODING`: Forced to `utf-8`.
- `PYTHONUTF8`: Forced to `1`.

Note: Google Antigravity is a desktop IDE environment and is available only through `along run antigravity` / `along run agy`. It is not offered as a headless orchestrator runtime.

### 6.2 Headless Agent CLI Runtime Adapters

Headless CLI runners (`alongkit.runner`) provide non-interactive process supervision for autonomous agent workflows across Claude Code, OpenAI Codex, OpenCode, and generic CLI workers.

#### Verified CLI Contracts and Fixtures
Each adapter's command-line interface is bound to a verified CLI release with `--help` and sample output fixtures stored in `tests/fixtures/runtimes/<tool>/<version>/`:
- **Claude Code (`ClaudeCodeRunner`, runtime: `claude`, `claude-code`)**: Verified against version `2.1.228`.
  - Command: `claude -p --output-format json --no-session-persistence [--model <model>] [--dangerously-skip-permissions]`
  - Output: Single JSON object (`type`, `subtype`, `is_error`, `result`, `total_cost_usd`, `usage`).
- **OpenAI Codex (`CodexRunner`, runtime: `codex`)**: Verified against version `0.158.0`.
  - Command: `codex exec --json --color never -C <repo_root> [-m <model>] [--sandbox workspace-write] -`
  - Output: Streaming JSONL events (`thread.started`, `turn.started`, `item.completed`, `turn.completed`).
- **OpenCode (`OpenCodeRunner`, runtime: `opencode`)**: Verified against version `1.18.32`.
  - Command: `opencode run --format json --dir <repo_root> [-m <model>] [--auto]`
  - Output: Streaming JSONL events (`step_start`, `text`, `tool_use`, `step_finish`).
- **Generic CLI (`GenericCliRunner`, runtime: `generic`)**: Executes custom binaries or commands, buffering line output.

#### Brief Delivery via Stdin
To protect against OS command-line argument limits (such as the 8191-character limit on Windows `cmd.exe` shims) and argument re-parsing issues, prompt briefs are passed exclusively via standard input (`stdin`). Standard input is closed (`DEVNULL`) when unused.

#### Allowlisted Process Environment
To prevent leakage of host secrets (such as Telegram bot tokens, global keys, or credentials belonging to other providers), child processes receive an allowlisted environment only:
- Core environment: `PATH`, `PATHEXT`, `HOME`, `USERPROFILE`, `LOCALAPPDATA`, `APPDATA`, `TEMP`, `TMP`, locale (`LANG`, `LC_*`).
- Runtime-specific keys:
  - Claude: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_*`.
  - Codex: `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `CODEX_HOME`.
  - OpenCode: `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENCODE_*`.
- Explicit passthrough: Configured via `env_passthrough: [VAR_NAME, ...]`.

#### Process-Tree Termination
Subprocess execution uses new process groups (`CREATE_NEW_PROCESS_GROUP` on Windows, `start_new_session=True` on POSIX). On execution timeout:
- Windows: Terminates entire process trees via `taskkill /PID <pid> /T /F`, preventing orphaned tool processes or lingering npm `.cmd` shims.
- POSIX: Signals process groups via `os.killpg(pgid, signal.SIGTERM)` followed by `SIGKILL` after a grace deadline.

### 6.3 Run Event Schema 2 & ACP Bridge Transport

Orchestrator stage events and live ACP agent updates share one versioned run event envelope (`scripts/alongkit/acp/events.py`, `RUN_EVENT_SCHEMA = 2`) with a single `run_id` across daemon, worker, and stream files (`.along/.daemon/runs/<run_id>.events.jsonl`):

```json
{
  "schema": 2,
  "seq": 1,
  "ts": "2026-12-20T00:00:00.000Z",
  "run_id": "pipe-abc123",
  "session_key": "opencode--ses_123",
  "slug": "example-issue",
  "stage_id": "implement",
  "role": "implementer",
  "runtime": "opencode",
  "kind": "tool_call.started",
  "turn_id": "turn-001",
  "item_id": "call-001",
  "data": {}
}
```

- **Monotonic `seq`**: Starts at `1` per run and resumes after the highest `seq` found on disk under `textio.file_lock`.
- **Event kinds (`RUN_EVENT_KINDS`)**: `run.started`, `stage.started`, `stage.completed`, `stage.failed`, `stage.retrying`, `run.needs_input`, `run.finished`, `session.initialized`, `turn.started`, `turn.completed`, `turn.cancelled`, `message.delta`, `message.completed`, `thought.delta`, `thought.completed`, `tool_call.started`, `tool_call.updated`, `tool_call.completed`, `plan.updated`, `file_change`, `permission.requested`, `permission.resolved`, `question.opened`, `usage.updated`, `error`.
- **Backward compatibility**: Orchestrator stage events retain legacy top-level keys (`event`, `pipeline`, `attempt`, `status`, `model`, `effort`, `duration_ms`, `detail`) while duplicating them in `data`. `daemon._fold_events` and SSE tailing accept both schema 1 and schema 2 events, using `seq` as SSE `id:` when present.
- **Redaction and transcripts**: All event `data` passes `Redactor` plus e-mail redaction (`[REDACTED_EMAIL]`). When `transcript_path` is set (`handoff.get_transcript_ndjson_path`), `message.delta` and `thought.delta` coalesce into completed records inside `.along/.session/<slug>/runs/<run_id>.transcript.ndjson`.
- **Stdlib transport & optional SDK**: `AcpStdioClient` (`scripts/alongkit/acp/client.py`) uses stdlib stdio JSON-RPC 2.0 only and never imports `agent-client-protocol` or `pydantic`. Optional payload validation lives in `scripts/alongkit/acp/models.py` behind the `acp` extra.
- **Escalation channel & correlation**: Before launch, `AcpRunner` scrubs host agent variables (`inference.scrub_host_agent_env`) and injects `ALONG_ISSUE_SLUG`, `ALONG_DAEMON_RUN_ID`, `ALONG_ESCALATION_DIR`, and `ALONG_ESCALATION_TIMEOUT` (default `120` s). Permission requests (`source: "acp"`, `kind: "tool"`) and agent questions (`kind: "question"`) share `<ALONG_ESCALATION_DIR>/<req_id>.{request,decision,withdrawn}.json`, failing closed on timeout and never auto-selecting `allow_always`.

- **Daemon decision writer & run history**: Only the runner daemon writes `<req_id>.decision.json`, using `hooks.escalation.write_escalation_decision` (temp file plus `os.link` for exclusive atomic creation; a concurrent second press returns `(False, existing_record)`). The daemon lists request states (`pending`, `approved`, `rejected`, `withdrawn`, `expired`) via `list_escalations` and appends each resolved outcome (`req_id`, `op_type`, `tool_name`, `outcome`, `by`, `at`) into the run record's `escalations` history array so Live Status Cards retain an auditable trail.



