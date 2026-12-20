---
protocol: along
slug: local-inference
title: Host Local Inference Endpoints
type: architecture
created: 2026-12-15
updated: 2026-12-20
tags: [inference, local-llm, host-config, runners, orchestration, acp, testing]
sources:
  - path: scripts/alongkit/inference.py
  - path: scripts/alongkit/runtime_home.py
  - path: scripts/alongkit/runner/codex.py
  - path: scripts/alongkit/runner/pi.py
  - path: scripts/alongkit/hostconfig.py
  - path: scripts/alongkit/commands/inference.py
  - path: config/along-host-config.schema.json
  - path: config/along-host-config.example.yaml
  - path: tests/along-home/config.yaml
  - path: tests/along-home/.env.example
  - path: tests/support/along_home.py
  - path: tests/conformance/acp_probe.py
  - path: tests/support/local_inference.py
---

# Host Local Inference Endpoints

`alongkit.inference` lets host operators configure local or private model endpoints once in `~/.along/config.yaml` and route supported Along runtimes (`claude`, `codex`, `opencode`, `pi`, `dsh`) cleanly without committing host paths, GPU parameters, or API keys to any repository.

---

## 1. System Topology & Overview

Repositories using Along remain completely decoupled from how a host serves models (for example llama.cpp, Ollama, vLLM, or a dedicated model-host wrapper):

- **"OpenAI-compatible" is not sufficient alone**: Claude Code speaks Anthropic Messages (`anthropic-messages`), Codex CLI speaks OpenAI Responses (`openai-responses`), and OpenCode speaks OpenAI Chat Completions (`openai-chat`). A single local gateway (such as `llama-server`) can serve all three on one port, so every endpoint declares its supported `apis` list explicitly and Along refuses runtimes whose wire API is missing.
- **No secrets in YAML**: Endpoint descriptors never hold literal tokens (literal `api_key:` values are rejected by `hostconfig.check_secrets`). When authentication is enabled, `api_key` holds a Docker Compose reference such as `"${LLAMA_LOCAL_API_KEY}"` whose value lives in `~/.along/.env` or the process environment. Single `${NAME}` references pass `NAME` directly to Codex/OpenCode; composite or defaulted expressions use generated `ALONG_INFERENCE_KEY_<ENDPOINT_UPPER>`. When absent or unset, Along supplies the non-secret placeholder `local-no-key`.

---

## 2. Core Components & Engine Implementation (`~/.along/config.yaml`)

Define endpoints under `inference:` in `~/.along/config.yaml` (validated by `config/along-host-config.schema.json` and `hostconfig._validate_inference`):

```yaml
inference:
  default: local
  endpoints:
    local:
      base_url: http://127.0.0.1:8080        # base origin without trailing /v1
      model: local                           # model identifier sent by runtimes
      context: 131072                        # positive integer context length
      apis: [openai-chat, openai-responses, anthropic-messages]
      api_key: "${LLAMA_LOCAL_API_KEY}"      # optional Compose ref; secret lives in ~/.along/.env
      health_path: /health                   # optional (default: /health)
      ensure: ["llama-ensure", "qwen35-9b"]  # optional argv list (no shell strings)
      ensure_timeout: 300                    # optional positive seconds (default: 300)
```

Validation rules:
- Endpoint names match `^[a-z0-9][a-z0-9_-]*$`.
- `default`, when set, must name an existing key in `inference.endpoints`.
- `base_url` must be an `http://` or `https://` URL with host.
- `model` must be a non-empty string; `context` a positive integer.
- `apis` must be a non-empty subset of `{openai-chat, openai-responses, anthropic-messages}`.
- `ensure`, when set, must be a non-empty argv list of non-empty strings (shell strings are rejected).
- `health_path` must start with `/`; `ensure_timeout` must be a positive number.
- `health_check` (optional boolean, default `true`): when `false` (for example on cloud endpoints without an unauthenticated `/health` route), `ensure()` skips probing and `show --health` reports `skipped (health_check: false)`. Setting `health_check: false` together with a non-empty `ensure` argv is a validation error.

---

## 3. Data Flow & Execution Workflow (`ensure` & Runtime Launch)

When `along inference ensure [<name>]` (or `--inference`) runs:
1. Along probes `GET <base_url><health_path>` (HTTP 2xx = healthy). Healthy endpoints return immediately without running `ensure`.
2. If unhealthy and `ensure` is omitted, `InferenceUnavailable` is raised.
3. Otherwise Along executes the `ensure` argv directly without a shell (`ensure_timeout` deadline).
4. **JSON stdout descriptor override**: if the last non-empty stdout line from `ensure` is a JSON object, any present keys among `base_url`, `model`, `context`, `apis`, and `profile` override the static fields for this invocation so launchers can report the real context window of the active profile. All other stdout text is ignored; stderr is preserved (with secrets redacted) on errors.
5. Along polls `health_path` every 2 seconds until 2xx within `ensure_timeout`.

Launcher scripts typically accept requests without restarting when the requested profile is already healthy, and emit a single compact JSON line on stdout with diagnostics directed to stderr.

---

## 4. Invariants & Failure Modes (Runtime Mapping & Redaction)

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

`inference.runtime_launch(runtime, endpoint, env_map)` computes a `Launch(env, secret_env, secret_refs, args, model, home_files, home_env)` object:

| Runtime | Wire API Required | Injected Env / Args |
| :--- | :--- | :--- |
| `claude`, `claude-code` | `anthropic-messages` | `ANTHROPIC_BASE_URL=<base_url>`, `ANTHROPIC_AUTH_TOKEN` (via `secret_env` when `api_key` resolves), `ANTHROPIC_API_KEY=""`, `ANTHROPIC_MODEL` + family/subagent model vars = `<model>`, `CLAUDE_CODE_MAX_CONTEXT_TOKENS=<context>`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, `API_TIMEOUT_MS=600000` |
| `codex` | `openai-responses` | `secret_env[<var>]` (single ref `NAME` or `ALONG_INFERENCE_KEY_<ENDPOINT_UPPER>`, else `ALONG_LOCAL_INFERENCE_KEY=local-no-key`), isolated temp `CODEX_HOME` (`config.toml`, `hooks.json`), appended `-c` args: `model_provider=along-local`, `model_providers.along-local.{name,base_url=<base_url>/v1,wire_api=responses,env_key}`, `model_context_window=<context>` |
| `opencode` | `openai-chat` | `OPENCODE_CONFIG_CONTENT` inline JSON declaring provider `along-local` (`@ai-sdk/openai-compatible`, `baseURL: <base_url>/v1`, `apiKey: "{env:<var>}"`, `models.<model>.limit`), `model: along-local/<model>` |
| `pi`, `pi-coding-agent` | `openai-chat` | `models.json` in run-scoped `PI_CODING_AGENT_DIR` (`BaseRunner._runtime_home_env`, temp dir deleted on exit/error) declaring provider `along-local` (`api: "openai-completions"`, `baseUrl: <base_url>/v1`, `apiKey: "$<var>"`, `models[0]` with `contextWindow` / `maxTokens` / `reasoning`), gate extension `extensions/along-gates.ts` copied via `runtime_home.prepare_pi_home()` (fail closed), `--provider along-local --model <model>`; `along inference env --runtime pi` writes the non-secret files to `<ALONG_HOME>/inference/pi/<endpoint>/` |
| `dsh`, `deepseek`, `deepseek-harness` | `openai-chat` | Non-secret Cordis overlay `along-patch.yml` (passed via `--patch <path>` before app flags such as `--json`, temp dir deleted on exit/error) disabling `llm-deepseek-account`, configuring `llm-pi-ai` provider `along-local` (`api: openai-completions`, `baseURL: <base_url>/v1`, `apiKeyEnv: DEEPSEEK_API_KEY`, model metadata), and setting `agent-default-model` to `along-local/<model>`; `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`, and `DEEPSEEK_API_KEY` (via `secret_env`/`secret_refs` or placeholder) remain set; `--model` is omitted on routed runs because `dsh 0.2.2-rc.5` rejects it; `along inference env --runtime dsh` writes `along-patch.yml` to `<ALONG_HOME>/inference/dsh/<endpoint>/` |
| `agy`, `antigravity` | - | Unrouted exception (maintainer subscription, Windows only); passing `--inference` exits `2` |
| `generic`, others | - | Refused with `InferenceUnsupported` (CLI exit code `2`) |

For cloud endpoints without an unauthenticated `/health` endpoint, set `health_check: false` (cannot be combined with `ensure`). `BaseRunner.build_env()` strips `inference.ROUTING_SCRUB_VARS` from host and caller-supplied `env_overrides` whenever `self.inference` is set, then applies runner-owned `_runtime_home_env` and `Launch.env` / `secret_env`.

*(Note: installed `pi` `1.8.0` ignores `OPENAI_BASE_URL` and treats bare `apiKey` identifiers in `models.json` as literal strings; generated `models.json` uses `"$<var>"` so Pi resolves the key from the child environment without writing secrets to disk. `PiRunner.cli_version` remains `"0.55.0"` to match the recorded stream fixtures under `tests/fixtures/runtimes/pi/0.55.0/`.)*

Secret safety:
- `Launch.secret_env` is excluded from `repr(Launch)`, `str(Launch)`, and `along inference env` outputs (which emit `secret_refs` var names only).
- `BaseRunner`, `along run --inference`, `PipelineOrchestrator`, and `tests/conformance/acp_probe.py` apply `secret_env` only to the spawned child process environment while masking dry-run payloads, run records, transcripts, and ACP fixtures as `<redacted>`.
- `BaseRunner.build_command()` appends `Launch.args` after `merge_args()` so multiple Codex `-c` flags are preserved alongside role defaults.

---

## 5. CLI, Pipelines, ACP Probe & Live Tests

- **Inspect / ensure / export env / launch interactively**:
  - `along inference show [--health] [--json]`
  - `along inference ensure [<name>] [--json]`
  - `along inference env --runtime <rt> [<name>] [--format json|sh|ps1] [--no-ensure]` (retained for shell workflows)
  - `along inference launch <runtime> [<endpoint>] [--dry-run] [-m|--model <id>] [-b|--binary <path>] [-- <extra args>]`
  See [Along CLI Command Reference](./topic--cli-reference.md).
- **Interactive launcher details (`inference.interactive_argv()`, `inference.scrub_host_agent_env()`, `runtime_home.needs_home()` / `prepare_for()`)**:
  - Fixed child-env construction order: copy `os.environ` -> drop `ROUTING_SCRUB_VARS` -> `scrub_host_agent_env()` (shared single source of truth imported by `tests/conformance/acp_probe.py`) -> set temp runtime home (`CODEX_HOME` or `PI_CODING_AGENT_DIR`) -> apply `Launch.env` (with optional `--model` env override for `opencode` / `dsh`) -> apply `Launch.secret_env`.
  - No headless automation flags (`-p`, `--print`, `--output-format`, `exec`, `--json`, `run`, `--format`, `--dangerously-skip-permissions`, `--no-session`, `--mode`, `headless`) are emitted; stdio inherits the terminal directly via `proc.run_passthrough()`.
  - Verified interactive argv (Windows host, 2026-12-20):
    - `claude` (`2.1.346`): `[binary]` (+ `--model <id>` only with an override).
    - `codex` (`0.178.0`): `[binary, "-m", <model>, *Launch.args, "--dangerously-bypass-hook-trust"]` inside a temp `CODEX_HOME` (deleted on exit or `KeyboardInterrupt`); `supports_codex_interactive_hook_trust()` probes `[binary, "--help"]` once (cached) and refuses with exit `2` if absent so hooks are never skipped.
    - `opencode` (`v2.4.2`): `[binary, "--standalone"]` (top-level `opencode` rejects `-m` and `--model`; `--standalone` starts a private server reading `OPENCODE_CONFIG_CONTENT`; `--model` updates the child-env JSON copy).
    - `pi` (`1.8.0`): `[binary, "--provider", "along-local", "--model", <model>]` inside a temp `PI_CODING_AGENT_DIR` (deleted on exit or `KeyboardInterrupt`).
    - `dsh` (`0.2.2-rc.5`): `[binary, "--profile", "web", "--patch", "<temp>/along-patch.yml"]` (`dsh` requires `--profile`, rejects `--model` on both `headless` and `web`, ships no `tui` profile, restricts `desktop` to Electron, and ignores `DEEPSEEK_BASE_URL`/`DEEPSEEK_MODEL` on its default Messages transport; `--model` updates both `DEEPSEEK_MODEL` and `along-patch.yml`).
  - `--dry-run` skips `ensure()`, temp directory creation, and process execution, emitting redacted JSON `{runtime, endpoint, cwd, command, env, scrubbed, runtime_home}` scrubbed through `scrub_literal_secrets()`.
  - Exit codes: child code (`0` on success), `1` on unavailable endpoint or missing binary (`127` if spawn fails), `2` on config/unsupported/wire-API/hook-trust refusal or bad arguments, `130` on interrupt.
- **Direct runner execution**: `along run <runtime> [--inference <name>]` (routed runtimes resolve `inference.default` when `--inference` is omitted and exit `2` if unset; legacy `--base-url` was removed and exits `2`).
- **Pipelines**: Set `inference: true` or `inference: <name>` on agent stages (`ClaudeCodeRunner`, `CodexRunner`, `OpenCodeRunner`, `PiRunner`, `DeepSeekHarnessRunner`). `PipelineOrchestrator` ensures each referenced endpoint once per pipeline run and validates stage option compatibility up front. See [Multi-Runtime Orchestration](./topic--multi-runtime-orchestration.md).
- **ACP conformance probe**: `python tests/conformance/acp_probe.py run --runtime claude --repo <path> --scenario create --inference local` (`--inference` is mutually exclusive with `--cmd`; for `codex`, `acp_probe` provisions an isolated temporary `CODEX_HOME` with `config.toml` and `hooks.json` via `alongkit.runtime_home` because `@agentclientprotocol/codex-acp` ignores `-c` CLI flags, sets the mode via `codex_sandbox_mode(..., transport="acp")` instead of Auto review `agent`, and records `hook_gap` when tool calls execute without hook events).
- **Opt-in live tests**: Use `require_local_inference(runtime=...)` from `tests/support/local_inference.py`. Default `python .along/scripts/test.py` runs remain hermetic and skip live tests unless `ALONG_LIVE_INFERENCE=1` is set.

### 5.1 Codex Headless Isolation, Hook Trust & Container Sandbox

When Along drives Codex through an inference endpoint (applies only to Codex processes launched by Along: `along run`, orchestrator, and `acp_probe`, never to a user's interactive `codex`):

- **Isolated `CODEX_HOME` (`scripts/alongkit/runtime_home.py`)**: `temp_runtime_home()` and `prepare_codex_home()` create a temporary directory containing `config.toml` (referencing `env_key` by variable name, never a secret literal) and `hooks.json` (installed via `install_codex_hooks(..., is_global=True, target_home=home)`), and delete it unconditionally on exit. `CodexRunner.execute_run()` passes this path through `BaseRunner._runtime_home_env` (applied in `build_env()` after `env_overrides` and before `Launch.env` / `secret_env`, cleared in `finally:`) so host `CODEX_HOME` and `~/.codex/auth.json` are hidden from the child without mutating `env_overrides`. Dry runs create no directory and display `CODEX_HOME=<temp, created at run>`.
- **One-shot hook trust fallback**: Along does not seed undocumented `hooks.state.<key>.trusted_hash` entries. One-shot `codex exec` runs with `--dangerously-bypass-hook-trust`; `CodexRunner` probes `[binary, "exec", "--help"]` once (cached by `(binary, cli_version)`) and raises `RuntimeError` if the flag is absent instead of running without Along hooks.
- **No Auto review (`agent`) mode**: ACP `agent` mode triggers Codex Guardian Review, which sends `response_format` alongside `tools` and fails with HTTP 400 on `llama.cpp`. `acp_probe` (and future ACP orchestration) always selects the mode from `runtime_home.codex_sandbox_mode(environ, transport="acp")`.
- **Container sandbox mode (`ALONG_CONTAINER=1`)**: Unprivileged Docker containers with `security_opt: no-new-privileges:true` cannot create `bwrap` user namespaces required by `workspace-write`. Only when `ALONG_CONTAINER == "1"` does `codex_sandbox_mode()` return `danger-full-access` (one-shot `--sandbox`) or `agent-full-access` (ACP mode), relying on the container boundary and `init-firewall.sh`. Outside containers both transports stay on `workspace-write`. Setting `ALONG_CONTAINER=1` manually on a host widens the Codex sandbox and should only be done inside an isolated container.
- **ACP transport status**: `runtime_home.CODEX_ACP_HOOKS_TRUSTED` is `False` because upstream `@agentclientprotocol/codex-acp` filters hooks on `source == "sessionFlags"` and skips user hooks in an isolated `CODEX_HOME`. Codex remains on the one-shot transport until upstream lists user hooks.

---

## 6. Test Configuration (`tests/along-home/`)

Opt-in live inference tests, Docker integration tests, and test-driven ACP probes use a dedicated repo-tracked host config at `tests/along-home/` instead of reading or copying the operator's personal `~/.along/config.yaml`:

- **Separation from personal host config**: Developer settings, local `ensure` commands, and personal secrets stay strictly in `~/.along/`. `tests/along-home/config.yaml` is committed in final Compose `${VAR:-default}` syntax with integer literal `context: 131072` and bare `api_key: "${ALONG_TEST_CLOUD_API_KEY}"`, so host migration is a no-op and read-only container mounts never fail on write.
- **Named endpoints**: Four explicit endpoints avoid magical `localhost` rewriting:
  - `host-local` (`${ALONG_TEST_HOST_URL:-http://127.0.0.1:8080}`): host-side tests against a local server on the host.
  - `docker-local` (`${ALONG_TEST_DOCKER_URL:-http://host.docker.internal:8080}`): container tests reaching the host server via `--add-host=host.docker.internal:host-gateway`.
  - `container-local` (`${ALONG_TEST_CONTAINER_URL:-http://127.0.0.1:8080}`): server running inside the container.
  - `cloud-test` (`${ALONG_TEST_CLOUD_URL:-https://api.deepseek.com}`, `api_key: "${ALONG_TEST_CLOUD_API_KEY}"`): cloud test endpoint validated offline here.
- **Overrides and `.env.example`**: `tests/along-home/.env.example` lists every variable referenced by `config.yaml` (`ALONG_TEST_ENDPOINT`, `ALONG_TEST_HOST_URL`, `ALONG_TEST_DOCKER_URL`, `ALONG_TEST_CONTAINER_URL`, `ALONG_TEST_CLOUD_URL`, `ALONG_TEST_CLOUD_API_KEY`, `ALONG_TEST_MODEL`). Copy it to git-ignored `tests/along-home/.env` for local overrides or secrets. Set `ALONG_TEST_HOME_SRC=<dir>` to point test helpers at an alternate source directory (since the test runner owns `ALONG_HOME` per run).
- **No runtime side effects**: `tests/support/along_home.py` never points `ALONG_HOME` directly at `tests/along-home/`.
  - On host runs, `use_test_along_home()` seeds a temporary copy under `<ALONG_TEST_RUN_ROOT>/live-home-XXXX` via `alongkit.testenv.seed_home()` and restores `ALONG_HOME` on exit. `require_local_inference()` enters it only after `ALONG_LIVE_INFERENCE=1` passes.
  - On Docker runs, `docker_run_args(endpoint)` passes `--add-host=host.docker.internal:host-gateway`, bind-mounts only `config.yaml` as `/home/along/.along/config.yaml:ro`, supplies optional `.env` exclusively via `--env-file` (never `-v`), and sets `ALONG_TEST_ENDPOINT=docker-local` and `ALONG_EXTRA_EGRESS=<host>:<port>`.
- **ACP probe override**: `python tests/conformance/acp_probe.py run ... --along-home <dir>` copies `config.yaml` and optional `.env` into a temporary `ALONG_HOME` for the probe and cleans it up in `finally`. Manual invocations without `--along-home` continue to use the process `ALONG_HOME` / `~/.along/config.yaml`.

---

## 7. Model & Host Chat Template Guidance

- **Agent loops**: Prefer dense ~9B GPU-resident weights with 128K context (`q8_0` KV cache), thinking/reasoning disabled (`--reasoning off`), and low sampling temperature (e.g. `0.2`) for reliable tool schemas and low latency.
- **Plumbing smoke tests**: Lightweight CPU models (e.g. Qwen3.5-4B or Gemma-4-E2B at 32K context) verify wiring without tying up VRAM, though smaller weights are less reliable in multi-turn tool loops.
- **Chat template caveat**: Headless agent CLIs (Claude Code, Codex) frequently inject mid-conversation `system` or `developer` messages during compaction and reminders. Standard upstream Qwen3.5 templates raise `System message must be at the beginning.`; apply a patched chat template in your host server configuration when using Qwen3.5 models.
