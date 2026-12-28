---
protocol: along
slug: multi-runtime-orchestration
title: Multi-Runtime Orchestration, Named Profiles & OpenObserve Observability
type: architecture
created: 2026-11-14
updated: 2026-12-28
tags: [orchestration, profiles, pipeline, opencode, antigravity, claude, codex, deepseek, pi, envcfg, caching, openobserve, telemetry, worktree]
sources:
  - path: scripts/alongkit/orchestrator.py
  - path: scripts/alongkit/orchestration_profiles.py
  - path: scripts/alongkit/envcfg.py
  - path: scripts/alongkit/commands/orchestrator.py
  - path: scripts/alongkit/webdev/steps.py
  - path: scripts/alongkit/webdev/runner.py
  - path: scripts/alongkit/runner/base.py
  - path: scripts/alongkit/runner/claude.py
  - path: scripts/alongkit/runner/codex.py
  - path: scripts/alongkit/runtime_home.py
  - path: scripts/alongkit/runner/deepseek.py
  - path: scripts/alongkit/runner/opencode.py
  - path: scripts/alongkit/runner/pi.py
  - path: scripts/alongkit/runner/antigravity.py
  - path: scripts/alongkit/telemetry/otlp.py
---

# Multi-Runtime Orchestration, Named Profiles & OpenObserve Observability

## 1. Overview and Problem Statement

Engineering tasks vary widely in complexity. A single-file bugfix or typo correction does not warrant multi-agent decomposition, while complex refactorings benefit from specialized models (such as an advanced model for architecture and planning, a cost-efficient or local code model for step implementation, and an independent model for code review).

To prevent operational overhead and excessive token consumption, Along separates task execution into configurable **Orchestration Profiles**. These profiles govern which agent runtime harnesses (Claude Code, OpenAI Codex, OpenCode, Google Antigravity, DeepSeek Harness, Pi Coding Agent) execute each phase, while streaming real-time OpenTelemetry (OTel) traces to an analytical backend such as **OpenObserve**.

---

## 2. Core Components & Engine Implementation

Along provides a decoupled engine architecture for multi-runtime task execution:

### 2.1 Orchestration Modes

Along supports three distinct operational modes:

1. **`direct` (Single-Agent Fast-Path)**:
   - A single agent runtime handles the entire task in one continuous session.
   - Skips dedicated Scout and Reviewer subagent phases.
   - Ideal for S-size tasks (1-2 files), documentation updates, and straightforward fixes.

2. **`team-native` (In-Harness Sequential Roles)**:
   - Execution is divided into deterministic roles (`scout`, `architect`, `implementer`, `reviewer`).
   - All roles run within a single provider harness (for example, native Antigravity subagents or Claude Code `Task` tools, falling back to a single-agent Ralph loop when subagents are unavailable).
   - Suitable for M-size tasks requiring structured planning and review without cross-runtime switching.

3. **`cross-runtime` (Heterogeneous Multi-CLI Orchestration)**:
   - Supervised by `CrossRuntimeOrchestrator`.
   - Each role is dispatched to a dedicated CLI process and model configuration (for example, Claude Code for planning, OpenCode for coding, Codex or Antigravity for review).
   - Artifacts and state are synchronized via the repository session blackboard (`.along/.session/<slug>/`).
   - Designed for L/XL tasks and specialized enterprise or air-gapped environments.

### 2.2 Named Profiles Configuration & Schema

Profiles are defined as declarative YAML documents stored in `.along/orchestration/<name>.yaml`. Shorthand configs can also reside directly in `.along/config.yaml`.

```yaml
name: "cross-tiered"
description: "Tiered multi-agent execution with Claude planner and OpenCode worker"
mode: "cross-runtime" # direct | team-native | cross-runtime
workspace: "inherit"  # inherit | worktree
timeout: 1800         # global timeout in seconds

roles:
  scout:
    runtime: "claude-code"
    model: "claude-3-7-sonnet"
    timeout: 600
    args: ["--permission-mode", "headless"]

  architect:
    runtime: "claude-code"
    model: "claude-3-7-sonnet"
    timeout: 900

  implementer:
    runtime: "opencode"
    model: "qwen2.5-coder:32b"
    timeout: 1800
    args: ["--variant", "code"]
    inference: "local-coder"

  reviewer:
    runtime: "codex"
    model: "o3-mini"
    timeout: 600
```

For a simple single-agent profile (`.along/orchestration/direct.yaml`), omit `runner.runtime` to inherit the configured operational default (or set `runtime` explicitly):

```yaml
name: "direct"
description: "Default single-agent fast path"
mode: "direct"
workspace: "inherit"
runner:
  model: "claude-3-7-sonnet"
  timeout: 1200
```

---

## 3. Data Flow & Execution Workflows

### 3.1 Parameter Resolution Cascade & Operational Precedence

Operational settings (`runtime`, `model`, `effort`, and per-role `roles.<role>.*`) resolve through `service_config.resolve_operational_defaults()` in strict low-to-high precedence:

1. **`~/.along/config.yaml`** (`host-config`): Host-wide defaults (`defaults:` + `service:`) managed by `along config set --scope host`, applied once.
2. **Explicit override file `--config` / `ALONG_SERVICE_CONFIG`** (`host-override`): Host-wide operator override YAML/JSON file.
3. **Repository Config** (`repo:.along/config.yaml`): `.along/config.yaml` (unmigrated legacy `along.json`, `along.yaml`, `along.yml`, `.along/config.json`, `.along/config.yml` are read in memory with a deprecation warning until migrated).
4. **Host Per-Repo Block** (`host-repo`): `repos.<repo_key>` in `~/.along/config.yaml` (then explicit override file), allowing a VPS operator to pin settings per repository.

### 3.2 ACP Runtime Registry, Transport Selection & Fallback

Runtime registration is centralized in `scripts/alongkit/runner/registry.py` (`REGISTRY` of frozen `RuntimeSpec` entries). `RUNNER_MAP`, `ORCHESTRATOR_RUNTIMES`, `VALID_RUNTIMES`, and `service_config._get_runner_class` derive from it, while `spec.inference_api` delegates dynamically to `inference.RUNTIME_API_MAP`.

| Runtime | Default transport | ACP command / pin | Preflight conditions |
| :--- | :--- | :--- | :--- |
| `opencode` | `acp` | `opencode acp` (`2.4.2`) | `opencode >= 2.3.2` for V2 gate plugin |
| `claude` (`claude-code`) | `acp` | `npx -y @agentclientprotocol/claude-agent-acp@0.117.1` | `npx` on PATH; `python3` on POSIX |
| `antigravity` (`agy`) | `acp` (Windows only) | `agy acp` (`1.5.27`) | Blocked on non-Windows OS |
| `codex` | `oneshot` unless `CODEX_ACP_HOOKS_TRUSTED` | `npx -y @agentclientprotocol/codex-acp@2.14.0` | Trusted hooks flag and `node >= 22.15` |
| `pi`, `dsh`, `generic` | `oneshot` | None | Oneshot only |

Transport precedence (`registry.select_transport`):

1. CLI `--transport acp|oneshot`
2. Stage or role `transport` field
3. Repository config `runtimes.<name>.transport` (via `repoconfig.load_repo_config()`)
4. Registry default transport

When `acp` is selected and `registry.preflight_acp(spec)` returns a reason string:
- If a oneshot runner exists, the orchestrator logs `[Warning] ACP unavailable for <runtime>: <reason>; using oneshot` to stderr, records `transport_fallback` on the run/stage record, and runs the oneshot adapter.
- If no oneshot runner exists (for example `agy` on Linux), preflight raises `RuntimeNotConfiguredError`.

ACP role modes strictly exclude bypass modes (`bypassPermissions`, `bypass-permissions`, `danger-full-access`, `full-access`, `agent`); read-only roles select `plan` or `read-only`, and write roles select non-bypass edit modes (`acceptEdits`, `accept-edits`, `auto`, `workspace-write`, `build`).
5. **Environment Variables** (`env`): `ALONG_PIPELINE_RUNTIME`, `ALONG_PIPELINE_MODEL`, `ALONG_PIPELINE_EFFORT` from the merged env map (process env > host `.env` > repo `.env`). `ALONG_RUNTIME` is never used for execution selection; it identifies the host harness.
6. **CLI / UI / API Overrides** (`cli`): Explicit flags (`--runtime`, `--model`, `--effort`, `--scout`, etc.) or `POST /api/runs` body overrides.

Profile and role rules:
- **No silent runtime fallback**: `DEFAULT_RUNTIME` is `None`. Unconfigured hosts/repos resolve `runtime: None` (`unset`). Implicit profiles (`direct`, `team-native`) and built-in pipeline templates (`webdev-verify`, `team-loop`) inherit the resolved default; explicitly selected multi-runtime profiles (such as `cross-tiered`) keep their declared per-role runtimes.
- **Role resolution**: Effective `roles.<role>.{runtime,model,effort}` takes the highest-ranked role-specific setting across config layers (1-4), falling back to the resolved top-level value, with `env` (5) and `cli` (6) overrides on top.
- **Fail-fast preflight**: Before creating claims, worktrees, or running preceding stages, `CrossRuntimeOrchestrator` (when `dry_run=False` and `runner_factory is None`), `PipelineOrchestrator` (for `kind == "agent"` stages), `RunnerDaemon` / `POST /api/runs` (HTTP `422`), and `along run <adapter>` verify that `runtime` is configured and its CLI binary exists (honoring `--binary`). Read-only Dashboard/KB/git commands and shell-only (`run:`) pipelines succeed without an LLM runtime.
- **Migration for existing installs**: Restore the previous host-wide default on an existing VPS or workstation with `along config set --scope host --runtime claude-code`.

Named orchestration profiles resolve in cascade order: CLI overrides -> Issue front-matter (`orchestration:`) -> `.along/orchestration/<name>.yaml` -> `.along/config.yaml` (`orchestration:`) -> built-in `direct` profile.

### 3.2 Phased Execution Lifecycle

The execution lifecycle coordinates across isolated subprocesses:

1. **Phase 1: Scout (Research)**: Generates `research.md` containing symbols, dependencies, and blast radius.
2. **Phase 2: Architect (Living Plan)**: Creates `plan.md` with numbered steps (`Step 1`, `Step 2`). Requires human or automated plan approval before mutating code. Pass `--auto-approve-plan` (or set `ALONG_ARCHITECT_SELF_APPROVAL=1`) to approve the architect's plan for that run and advance straight to implementation; waiting issue plans still require `along plan approve`.
   - **Questions**: Every role brief includes an `## Asking the Operator` contract telling the agent to create a question file via `along question create` (or write `.along/.session/<slug>/questions/q-<N>.md` directly) and pause. Any open question pauses the run with status `needs-input`; operators answer via `along question answer <slug> <qid> --answer "<text>"`, inline in an interactive terminal during `along orchestrate` (up to 10 rounds, recorded as `operator-cli`), or from Telegram in daemon runs (planned under `feat--agent-execution-gate-telegram`).
3. **Phase 3 & 4: Step Implementation & Review Loop**:
   - `Implementer` executes Step N, updates code, and records touched files.
   - `Reviewer` audits git diff, executes automated tests, and issues a verdict (`PASS` / `FAIL`).
   - On `PASS`, advances to Step N+1. On `FAIL`, increments retry counter and feeds defects back into the prompt.
4. **Phase 5: Wrap & Closeout**: Reconciles history, synchronizes knowledge base projections, and creates release commit.

### 3.3 Universal `stages:` Pipeline Engine (`along orchestrate pipeline`)

In addition to 4-role issue profiles (`scout`, `architect`, `implementer`, `reviewer`), `PipelineOrchestrator` (`scripts/alongkit/orchestrator.py`) executes arbitrary declarative `stages:` YAML/JSON workflows without requiring a `mode:` field or an active `.along/ISSUES/` session:

```bash
along orchestrate pipeline tests/pipelines/opencode-two-stage/pipeline.yaml \
  --set out_dir=testing/opencode-smoke \
  --effort medium \
  --events-file testing/opencode-smoke/events.jsonl
```

To hand a pipeline file to the runner daemon instead of running it in the terminal, use `along daemon run --pipeline <name>`: see [Give the Daemon a Task](./topic--daemon-tasks.md).

#### Pipeline Schema & Stage Fields

A pipeline file declares top-level `stages:` (validated by `alongkit.orchestration_profiles.validate_pipeline_dict()`):
- **`vars` and `defaults`**: Default template variables (`{workspace}`, `{config_dir}`, `{out_dir}`, overridden via `--set KEY=VAL` using targeted `{var}` substitution that preserves JSON and JS braces) and default `runtime`, `model`, `effort`, `timeout`, `args`, `env_passthrough`, and `interactive` (boolean, default `false`).
- **Deterministic `run:` stages**: Execute shell commands in `working_dir` (default `repo_root`) with process-group isolation. Commands starting with `along ` automatically rewrite to `"<python>" "<scripts>/along_exec.py"` in uninstalled dev checkouts.
- **Universal `agent:` stages**: Support `runtime`, `model`, `effort`, `args`, `env_passthrough`, `timeout`, `skills` (injects `skills/<name>/SKILL.md`), `context_files` (fails fast on missing required inputs in live runs), `prompt` or `prompt_file`, `output_file` + `extract` (`raw`, `markdown`, `yaml`, `json` with syntax validation and atomic writes), `validate` (post-stage shell check), and `expect_verdict` (`VERDICT: PASS|FAIL`).
- **Bounded `on_fail` rework loops**: `on_fail: <stage_id>` (targeting the current or an earlier stage) + `max_retries` (default `2`) injects failure stderr, validation errors, or `VERDICT: FAIL` excerpts under `## Rework Feedback (Attempt N)` on retry.
- **Interactive Pause (`interactive: true`) vs Fail-Fast Autonomous Guard**: Stages default to `interactive: false` (alias `allow_needs_input`). When a `run:` stage exits with `EXIT_NEEDS_INPUT` (`3`) or JSON `{"status": "needs-input"}`, or an `agent:` stage returns `outcome: "needs-input"`:
  - If `ALONG_PROFILE=autonomous` (`profiles.autonomous_from_env()`) OR `interactive` is `false`, `PipelineOrchestrator` bypasses `on_fail` retries and fails fast immediately (`status: "failed"`, reason `"Stage '<id>' requires interactive operator input in unattended run"`).
  - If `interactive: true` and not autonomous, `PipelineOrchestrator` pauses without triggering `on_fail`, emits `needs_input` + `run_finished`, writes a resumable checkpoint JSON (`--checkpoint-file <path>`, or `.along/.session/<slug>/runs/<run_id>.checkpoint.json` when bound via `--issue`), and exits with code `3`.

#### Shipped Pipeline Templates & Checkpoint Resume

`alongkit.orchestration_profiles` ships built-in `stages:` templates (`BUILTIN_PIPELINES`, discoverable via `along orchestrate pipeline --list` and `list_pipeline_names(repo_root)`), resolved via `resolve_pipeline_config()`. Repository templates in `.along/orchestration/<name>.yaml` take precedence over built-ins:
- **`webdev-verify`** (alias `webdev-compile-and-verify`): Variables `input` (`checklist.md`), `out` (`scenario.yaml`), `issue` (`unbound`), `headless_flags` (`""`). Executes `scaffold` (`along webdev checklist compile "{input}" --issue "{issue}" --out "{out}.skeleton.yaml"`) -> `compile_scenario` (`agent:` with `skills: [along-webdev]`, `extract: yaml`, `validate: along webdev validate "{out}" --strict`) -> `verify_browser` (`run: along webdev run "{out}" {headless_flags} --json`, `interactive: true`, `on_fail: compile_scenario`).
- **`team-loop`**: Variables `task`, `test_cmd` (`along test`), `out_dir` (`testing/team-loop`), `review_out` (`{out_dir}/review.md`). Executes `implement` (`agent:`) -> `test` (`run: "{test_cmd}"`, `on_fail: implement`) -> `review` (`agent:`, `expect_verdict: true`, `output_file: "{review_out}"`, `on_fail: implement`).

Paused runs resume cleanly from `paused_stage` (preserving `run_id` and `vars_map`, and skipping completed preceding stages with `stage_skipped` events):

```bash
along orchestrate pipeline webdev-verify --set input=checklist.md --set out=scenario.yaml --checkpoint-file run.checkpoint.json
along orchestrate pipeline --checkpoint-file run.checkpoint.json --resume
along orchestrate pipeline webdev-verify --from-stage verify_browser --set out=scenario.yaml
```

#### Unified `.env` Interpolation (`alongkit.envcfg`)

`scripts/alongkit/envcfg.py` provides Docker Compose YAML interpolation (`${VAR}`, `${VAR:-default}`, `${VAR-default}`, `${VAR:?err}`, `${VAR?err}`, nested defaults, and `$$` for a literal `$`) across orchestration profiles, `stages:` pipelines, `.along/webdev.yaml`, and WebDev scenario YAMLs:
- Precedence (highest to lowest): `os.environ` > closest config/scenario directory `.env` > `.along/.env` > `<repo_root>/.env`.
- Bare `$VAR` and non-identifier `${...}` stay literal; legacy `${env:...}` is rejected with the rewritten Compose form. Preserved fields keep `${...}` verbatim: `stages[*].run`, `stages[*].command`, and `stages[*].prompt` in orchestration pipelines (`PIPELINE_PRESERVE_PATHS`); `services.*.env` in webdev config (`WEBDEV_PRESERVE_PATHS`, masked as `***KEY***` until `serve_up()`); and JS step fields (`eval`, `expr`, `wait_for.{js,expr,function}`) in webdev scenarios (`SCENARIO_PRESERVE_PATHS`). Prompt files loaded via `prompt_file` are interpolated; write `$${X}` for a literal. Child agent processes receive only allowlisted keys (`ENV_ALLOW`, `RUNTIME_ENV_ALLOW`, and explicit `env_passthrough`).

#### Runner `effort`, `allow_adhoc`, `RunResult.text` & Windows Prompt Transport

- **`effort` mapping**: `ClaudeCodeRunner` emits `--effort <level>`; `PiRunner` emits `--thinking <level>` (unless `--thinking` is already in `extra_args`); `OpenCodeRunner` formats `-m <model>#<effort>` when no `#` is present (warning on stderr if `model` is unset); `CodexRunner`, `DeepSeekHarnessRunner`, and `BaseRunner` warn on stderr without failing. Exposed on `along run <runtime> --effort <level>`.
- **`allow_adhoc` & `RunResult.text`**: Standalone pipeline stages pass `allow_adhoc=True` so `BaseRunner.execute_run()` keeps records in memory without writing `.along/.session/adhoc/`. All adapters populate `RunResult.text` and `record["text"]`.
- **OpenCode Windows `--file` transport**: On Windows (`os.name == "nt"`), multiline or `>4000` char prompts are written to a temporary `.md` file passed via `--file` and unlinked unconditionally in `finally:` (leaking zero files in `dry_run` or pure `build_command()`).

#### Structured JSONL Progress Events & Thread Safety

`PipelineOrchestrator` emits schema-1 events (`run_started`, `stage_started`, `stage_skipped`, `stage_retry`, `stage_finished`, `needs_input`, `run_finished`) to `on_event` callbacks and append-only UTF-8 JSONL when `--events-file` (or `--issue <slug>`, writing `.along/.session/<slug>/runs/<run_id>.events.jsonl`) is set. `session.unrecorded_files()` permits `runs/*.events.jsonl` and `runs/*.checkpoint.json` during `along wrap`. Both `CrossRuntimeOrchestrator` and `PipelineOrchestrator` guard `signal.signal()` registration with `threading.current_thread() is threading.main_thread()`.

#### Run Identity, Transcripts, Cancel, Resume & SSE Reconnect

- **One run, one id**: `along orchestrate` and `along orchestrate pipeline` accept `--run-id` (safe-id regex, exit 2 otherwise). The daemon passes its record's `run-*` id, so events, claims, checkpoints and the daemon record share it; standalone CLI runs still mint `orch-*` / `pipe-*` ids. Each stage runner keeps its own per-runner id for its run record.
- **Transcripts**: `BaseRunner.execute_run` writes the agent stdout/stderr (also for failed, spawn-failed and timed-out runs) to `<runs dir>/<run_id>.transcript.log`, redacted with `telemetry.redactor` and capped at 2 MiB (head and tail kept, atomic write). The run record carries the repo-relative path in `transcript`, and `text` is set before the record is written.
- **Cancel**: `BaseRunner` kills the agent tree on `SystemExit` / `KeyboardInterrupt` / any error while waiting. Under the daemon it writes `<daemon runs dir>/<run_id>.agent.json` (pid plus identity token); `RunnerDaemon.stop_run` kills the worker tree and, when the token still matches, the agent tree (POSIX agents live in their own session). Kills run outside `_queue_lock`; afterwards the daemon appends the missing `run_finished` (`cancelled`) event and releases the run's claim, so a hard kill (Windows `taskkill /F`) leaves no stale state and the slug can be re-enqueued at once. Orphan reconciliation after a daemon restart uses the same sidecar.
- **Resume**: `PipelineOrchestrator` writes its checkpoint after every finished stage and on failure (`status`: `running` / `failed` / `completed` / `needs-input`) including `attempt_counts`, `retry_counts` and `pending_feedback`, and restores all three on `--resume`, so the retry budget survives. Resume loads only the run's own checkpoint (`--checkpoint-file`, or `<run_id>.checkpoint.json` with `--run-id`); the old "newest checkpoint of the issue" fallback is gone. `RunnerDaemon.resume_run` refuses a `failed` / `interrupted` pipeline run whose checkpoint file is missing (`RunConflictError` naming the file).
- **Failure cause**: a run that ends early sends `stage_finished` (`failed` or `timeout`) for its last stage and a `run_finished` whose `detail` names the role, the runtime, the exit code and the agent's own last message, redacted and cut to 200 characters. `along daemon stop` settles the records of the runs it cut short as `interrupted`.
- **Stage options**: routed runners (`ClaudeCodeRunner`, `CodexRunner`, `OpenCodeRunner`, `PiRunner`, `DeepSeekHarnessRunner`) declare `SUPPORTED_STAGE_OPTIONS = frozenset({"inference"})`. Routed stages resolve `inference.default` when `inference:` is omitted (exit/fail with a hint if unset); legacy stage `base_url` was removed and fails validation naming `inference.endpoints` / `inference: <name>`. A pipeline stage using an option its runtime does not support fails at the start of the run with `run_finished` (`failed`); `inference` endpoints are ensured once per pipeline run per endpoint name (never during `dry_run`); a runner construction error inside `run()` becomes a failed stage the same way. Issue-run `effort` overrides are passed to the worker. See [Host Local Inference Endpoints](./topic--local-inference.md).
- **Codex transport and isolated runtime home contract**: `BaseRunner._runtime_home_env` carries ephemeral per-run home variables (applied after `env_overrides` and before `Launch.env` / `secret_env`, cleared in `finally:`), keeping `env_overrides` separate for routing rules. When `inference` is set, `CodexRunner` provisions an isolated `CODEX_HOME` with `config.toml` and `hooks.json` via `alongkit.runtime_home` and passes `--dangerously-bypass-hook-trust` after probing `codex exec --help` (failing closed if absent); runs without `inference` remain unchanged. Because `runtime_home.CODEX_ACP_HOOKS_TRUSTED` is `False`, Codex stays on the one-shot transport until upstream `codex-acp` trusts user hooks; `runtime_home.codex_sandbox_mode(environ, transport=...)` selects `workspace-write` on hosts and `danger-full-access` / `agent-full-access` only when `ALONG_CONTAINER=1` (never ACP `agent`).
- **State locking and daemon housekeeping**: `textio.file_lock` (O_EXCL lock file, stale recovery) guards every `state.json` / `blackboard.json` read-modify-write (`session.state_lock`); a lock timeout raises instead of dropping the update. The daemon honours `stop_grace_seconds` at shutdown, counts stopping workers toward `concurrency`, and folds run events incrementally from a cached byte offset.
- **SSE**: `GET /api/runs/{id}/events` ends a stream after `max_idle_seconds` without a new event (not total age), tags every `stage_event` with `id: <index>` and replays only later events for `Last-Event-ID`; the repo watcher heartbeats every 15 s. The dashboard keeps the `EventSource` on transient errors (the browser resends `Last-Event-ID`) and reconnects with backoff when it is closed, dropping replayed ids.

### 3.4 OpenAI-Compatible Proxy Prompt Caching & Headless Prompt Delivery

Custom OpenAI-compatible endpoints and headless CLI wrappers introduce two common operational failure modes: silent prompt-cache misses across proxies and process hangs from stdin vs positional argument mismatches.

#### OpenAI-Compatible Proxy Caching Compatibility
When configuring runtimes such as OpenCode with `@ai-sdk/openai-compatible` or routing requests through a custom OpenAI-compatible proxy, sessions can exhibit 0% prompt cache hits (`cache_read_tokens = 0`) even when native upstream providers achieve high prefix cache reuse:
- **Response schema mismatch (`prompt_cache_hit_tokens` vs `cached_tokens`)**: DeepSeek-style endpoints report prefix cache hits in `usage.prompt_cache_hit_tokens` (and cache misses in `usage.prompt_cache_miss_tokens`), whereas `@ai-sdk/openai-compatible` and standard OpenAI chat completions expect `usage.prompt_tokens_details.cached_tokens`. Proxies that pass responses through without translating `prompt_cache_hit_tokens` into `prompt_tokens_details.cached_tokens` report zero cached reads downstream.
- **Upstream prefix affinity**: Intermediate load balancers or stateless proxies that rotate backend workers or strip session/routing affinity break prefix caching on the upstream inference engine.
- **Prefix stability**: Injecting dynamic timestamps, changing system prompt headers, or reordering tool definitions between turns invalidates the cached prompt prefix.

Recommendations for cache-compatible operation:
1. Prefer native provider adapters or OpenAI-compatible proxies verified to preserve upstream prefix affinity and translate `prompt_cache_hit_tokens` into `prompt_tokens_details.cached_tokens`.
2. Keep system prompts, tool schemas, and static instruction prefixes deterministic across turns.
3. Monitor `cache_hit_ratio_pct` via `format_usage_summary` output surfaced by `along run`, `along wrap`, and `along doctor` (computed as `round(cache_read_tokens / (input_tokens + cache_read_tokens) * 100, 1)`). `DeepSeekHarnessRunner` (`scripts/alongkit/runner/deepseek.py`) and `OpenCodeRunner` (`scripts/alongkit/runner/opencode.py`) normalize `cache_read_tokens`, `prompt_cache_hit_tokens`, and `step_finish.part.tokens.cache.read` automatically.

#### Headless Prompt Delivery (`brief_via_stdin`) & Timeout Safety Net
- **Stdin vs positional CLI delivery**: `BaseRunner`, `ClaudeCodeRunner`, `CodexRunner`, `DeepSeekHarnessRunner`, and `PiRunner` (`pi -p --mode json --no-session`) default to `brief_via_stdin = True` (passing `"-"` where required and streaming the prompt over `stdin`) to stay below OS command-line limits such as Windows `cmd.exe` 8191-character limits. `OpenCodeRunner` defaults to `brief_via_stdin = False` because OpenCode 2.3.2+ expects the prompt as a positional CLI argument (`opencode run --format json ... <prompt>`). When wrapping custom DSH-compatible binaries that expect a positional argument rather than stdin, instantiate `DeepSeekHarnessRunner(..., brief_via_stdin=False)`.
- **Timeout safety net**: If a headless CLI expects positional arguments while receiving stdin (or stalls against an unresponsive endpoint), an unbounded `communicate()` call hangs indefinitely. `DeepSeekHarnessRunner` enforces a positive timeout safety net (`DEFAULT_TIMEOUT_SECONDS = 600`, overridable via `timeout` or `timeout_seconds`), terminating the full child process tree via `proc.kill_process_tree` on `subprocess.TimeoutExpired` and returning a structured `outcome: "timeout"`, `exit_code: 124` run record.

---

## 4. Invariants, Security Boundaries & Failure Modes

<!-- along:routing-rule:start -->
### Routing rule (normative)

Applies only to harness processes Along starts (`along run`, orchestrator stages, daemon and pipelines, `along inference launch`). A harness the operator opens under their own login is not affected; Along only installs hooks and gates there.

Selection order: stage `inference:` or `--inference <name>` -> `inference.default` -> exit `2` (no login fallback). Endpoint names under `inference.endpoints` are free-form.

1. Along reads the selected endpoint from `~/.along/config.yaml`, adapts it to the harness, and launches the harness through it.
2. The endpoint may be local (llama.cpp) or cloud (for example DeepSeek, any OpenAI-compatible service).
3. A harness never uses its own login or subscription as inference source: no `~/.codex/auth.json`, no Google or ChatGPT account login, no OAuth. Host variables that carry such authentication are removed from the child environment.
4. Same rule on Windows and Linux, in tests, in the ACP probe, in WebDev and in orchestration.
5. Exception: `agy` (Antigravity) is not routable through the Along config here. Its runs use the maintainer's subscription on Windows only and are labelled as such. It is out of scope.
<!-- along:routing-rule:end -->

1. **Fail-Open Telemetry Invariant**:
   Network failures, timeouts, or unreachable OpenObserve instances MUST NOT halt or crash orchestrator execution. Failed span batches are safely appended to local disk WAL files (`.along/.session/<slug>/telemetry/spool.wal`).
2. **Single-Run Concurrency Claim**:
   Only one supervisor run may hold an active lock on an issue at any given time. Process claims are recorded in `state.json` with bounded TTL margins (`CLAIM_TTL_MARGIN_SECONDS = 300`).
3. **Plan Approval Guard**:
   Source code mutation is strictly locked until a living plan is verified and approved (`[gate: require-plan-approval]`).
4. **Workspace Isolation**:
   When configured with `workspace: worktree`, work is executed in an isolated git worktree branch linked with directory junctions for `node_modules` and `.venv`, protecting the parent working tree.


---

## 5. OpenObserve Telemetry Integration

During orchestration, `CrossRuntimeOrchestrator` instruments every execution phase with standard OpenTelemetry traces sent over OTLP/HTTP to OpenObserve.

### 5.1 Telemetry Configuration

Telemetry settings can be set in `.along/config.yaml` (secrets via `${VAR}` in git-ignored `.along/.env` or `~/.along/.env`) or via standard OpenTelemetry environment variables:

```yaml
telemetry:
  endpoint: "http://localhost:5080/api/default/v1/traces"
  headers:
    Authorization: "Basic YWRtaW5AZXhhbXBsZS5jb206UGFzc3dvcmQxMjM="
  service_name: "actdim-along"
  timeout: 3.0
```

Environment variables supported (read from the shell first, then `.along/.env`, then `~/.along/.env`; see `alongkit.telemetry.otlp.resolve_telemetry_config`):
- `OTEL_EXPORTER_OTLP_ENDPOINT`: Base URL per the OpenTelemetry spec; Along appends `/v1/traces` (e.g. `http://localhost:5080/api/default` -> `http://localhost:5080/api/default/v1/traces`). A value that already ends with `/v1/traces` is used as is.
- `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`: Full traces URL, used verbatim; wins over `OTEL_EXPORTER_OTLP_ENDPOINT`.
- `OTEL_EXPORTER_OTLP_HEADERS`: Comma-separated or key-value headers (e.g. `Authorization=Basic YWRtaW46cGFzc3dvcmQ=`).
- `OTEL_SERVICE_NAME`: Logical service identifier (defaults to `actdim-along`).

`along telemetry status` resolves the endpoint the same way and probes it with these headers; HTTP 401/403 is reported as `authentication rejected`, not as connected.

### 5.2 Span Hierarchy and Semantic Conventions

Every orchestration run generates a structured trace hierarchy:

- **Root Span**: `along.orchestrator.run`
  - Attributes:
    - `along.issue.slug`: Target issue slug.
    - `along.orchestration.profile`: Profile name (e.g. `cross-tiered`).
    - `along.orchestration.mode`: Execution mode (`direct`, `team-native`, `cross-runtime`).
    - `along.run.id`: Unique orchestrator execution identifier.
    - `along.workspace.mode`: `inherit` or `worktree`.

- **Phase Spans (Child Spans)**:
  - `phase.scout`: Execution of the research/scout role.
  - `phase.architect`: Generation and validation of `plan.md`.
  - `phase.step.<N>`: Implementation of step N by the designated worker.
    - Attributes: `runner.runtime`, `runner.model`, `step.number`, `process.exit_code`.
  - `phase.reviewer.<N>`: Audit of step N against reviewer rubrics.
    - Attributes: `reviewer.verdict` (`PASS` | `FAIL`), `reviewer.retries`.

### 5.3 Fail-Open Disk Spooling

Telemetry is strictly non-blocking and fail-open:
- If the OpenObserve server is offline, returns an HTTP error, or times out, spans are spooled to local disk in `.along/.session/<slug>/telemetry/spool.wal`.
- Telemetry network failures never cause orchestrator execution or test suites to fail.

---

## 6. Strategic Positioning: Quality Governance vs Process Multiplexers

When evaluating AI multi-agent orchestration for production engineering, it is crucial to distinguish between two fundamentally different layers of the software stack: **Infrastructure Process Multiplexers** and **Engineering Governance Protocols**.

### 6.1 The Limits of Pure Process Multiplexing (T3 Code, Herdr, BB IDE)

Recent desktop applications such as T3 Code, Herdr, and BB IDE function primarily as **Host Runtime Multiplexers and Terminal Switchboards**:
- **What they solve:** They manage OS-level processes, PTY sessions, WebSockets, desktop tabs, and git worktree directories, allowing a developer to run multiple terminal CLI sessions (Claude Code, Codex, Cursor) side-by-side.
- **Where they stop:** To a process multiplexer, the AI coding agent is an uninspected black box. The runner captures `stdout`, detects whether the process is idle or busy, and waits for exit code 0. It has no understanding of repository architectural invariants, test regressions, negative constraints, or whether the agent fabricated its verification claims.
- **The failure mode in real projects:** Running 5 uncoordinated agents in separate terminal windows without an engineering protocol rapidly produces merge conflicts, architectural drift, instruction decay, and unverified commits.

### 6.2 The Along Protocol Advantage: Deterministic Engineering Control

Along operates at the **Repository, Protocol, and Living Memory Layer**:
- **Living State Machine:** Tasks progress through deterministic, auditable roles: Supervisor -> Scout (read-only research) -> Architect (living plan) -> Implementer (step execution) -> Reviewer (rubric verification) -> Reassess (retry control) -> Wrap.
- **Quality Gates:** Code edits unlock only after explicit plan approval (`[gate: require-plan-approval]`); commits are strictly bound to issue slugs (`[gate: commit-issue-binding]`); and sessions cannot close without passing tests (`[gate: test_before_stop]`).
- **Unified Observability via OpenObserve:** Rather than parsing raw terminal streams, Along streams structured OpenTelemetry and OpenInference traces directly into OpenObserve, exposing exact step durations, token costs, runner exit codes, and failure events across all heterogeneous CLIs.
- **Git-Committed Memory:** State is not trapped in ephemeral application databases or local caches. Architectural decisions (ADRs), issue history, session logs, and living plans are committed directly to Git, surviving machine migrations and team handoffs.

### 6.3 Layered Symbiosis

Along does not compete with process multiplexers; it complements them:

```text
+-------------------------------------------------------------+
| User Interface & Terminal Layer (T3 Code, Herdr, Ghostty)   |
| (Manages PTYs, windows, notifications, remote access)       |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
| Along Engineering Protocol Layer (along-team, alongkit)     |
| (Living Plan, Quality Gates, ADRs, Blast Radius, Blackboard)|
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
| Heterogeneous Agent Runtimes (Claude, Codex, OpenCode, AGY) |
| (Code generation, reasoning, tool execution)                |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
| Observability Layer (OpenObserve / OTLP)                    |
| (Real-time traces, span metrics, error events, audit logs)  |
+-------------------------------------------------------------+
```

An agent running inside Herdr, T3 Code, or a cloud VPS runner that adopts the Along protocol transforms from an unconstrained terminal process into a disciplined senior engineer that plans before modifying code, verifies every step against automated rubrics, and emits transparent telemetry.

### 6.4 Comparative Evaluation Matrix

| Capability / Invariant | Host Process Multiplexers (T3 Code, Herdr, BB IDE) | ActDim Along Protocol |
| :--- | :--- | :--- |
| **Primary Scope** | OS-level PTY/terminal multiplexing, process supervisor, and desktop GUI | Repository-level engineering protocol, living memory, and quality gates |
| **Verification & Review** | None (relies on model self-reporting and exit code 0) | Independent Reviewer role with deterministic pass/fail rubrics and retry limits |
| **Living Plan & Approval** | None (unstructured conversational chat) | Formal `plan.md` state machine with mandatory human/supervisor approval gate |
| **Observability Standard** | Ephemeral terminal logs and UI websocket events | Standard OpenTelemetry (OTel) traces streamed to OpenObserve |
| **Project Memory Persistence** | Local SQLite, app-specific thread caches, or lost on exit | Versioned repository artifacts (`.along/ISSUES/`, `DECISIONS/`, `HISTORY.md`) |
| **Multi-Model Heterogeneity** | Can launch multiple CLI tools concurrently | Can orchestrate specific roles across different CLIs with shared blackboard |
| **CI/CD & Headless Portability**| Requires desktop GUI or running Node/Electron daemon | Zero daemon requirement; runs in pure CLI, CI/CD, or containers |

