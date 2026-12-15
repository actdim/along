# Plan: Host local inference endpoint

Execution Mode: Role-Based

Revision 2 (2026-12-15): rewritten against the code after `debt--unified-host-config-yaml` landed
(commit `387b0250`: `scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`,
`config/along-host-config.example.yaml`). Runner, ops, orchestrator and ACP probe integration points are
named with the functions that exist today.

## Session start

```powershell
along start host-local-inference-endpoint --allow-root D:\Tools\LlamaCPP
```

`D:\Tools\LlamaCPP` is outside the repo and not a Git repository yet; `--allow-root` is required for Step 1
(gate workspace-containment). A llama-server may already be running on `127.0.0.1:8080` with profile `qwen38`
(started by an earlier session); it may be stopped with `stop-server.ps1` once the new profiles work.

## Scope & Architecture

Along gets one host-level description of "the local model of this machine" in the `inference:` section of
`~/.along/config.yaml` and knows by itself how to point each supported runtime at it. How the server is
started is the host's business: Along runs the configured `ensure` command and checks health. The
operator's launcher folder `D:\Tools\LlamaCPP` is reworked as the first provider of that contract.

### What exists now (verified 2026-12-15)

| Piece | Where | State |
| :--- | :--- | :--- |
| Host config loader | `hostconfig.load_host_config(global_dir=, environ=, migrate=) -> HostConfig` | `HostConfig.inference: Dict` already filled (interpolated, defaults `{}`) |
| Secret guard | `hostconfig.check_secrets()` refuses literal values of keys ending `token`, `secret`, `password`, `api_key`; `check_env_var_names()` validates `*_env` values as variable names | applies to `inference:` already |
| Structural validation | `hostconfig.validate_host_config()`; `inference` only checked as "a mapping" (`_validate_mapping_section`, line ~472) | this issue adds `_validate_inference` |
| Schema | `config/along-host-config.schema.json`, `inference` = opaque `object` | this issue specifies it |
| Example | `config/along-host-config.example.yaml` and `hostconfig.EXAMPLE_TEMPLATE` | no `inference` block yet |
| Env map | `service_config.load_service_env()` (process env over `~/.along/.env`) | used for secret values |
| Runner env | `BaseRunner.build_env()` builds from an allowlist, then applies `self.env_overrides` (base.py ~276) | inference env goes through a new, separate field (see Step 4) |
| Runner argv | `BaseRunner.build_command()` -> `merge_args(cmd, extra, VALUE_FLAGS)` drops any extra flag already in base; Codex `VALUE_FLAGS` includes `-c` | Codex `-c` overrides must not go through `merge_args` |
| Dry-run output | `BaseRunner.execute_run()` dry payload prints `env` and `env_overrides` (base.py ~445-456) | secret values must be masked there |
| `along ops` | `commands/ops.py` ~296-411 parses `--base-url` per runner (`supports_base_url`) and builds `runner_kwargs` | add `--inference` |
| Pipelines | `orchestrator.py` ~1542-1573 builds `runner_kwargs` from stage (`args`, env, `base_url`); ~1595 validates stage options against `SUPPORTED_STAGE_OPTIONS` | add stage option `inference` |
| Runner ids | `claude`, `codex`, `opencode`, `pi`, `antigravity`, `deepseek`, `generic` | mapping keyed by these |
| ACP probe | `tests/conformance/acp_probe.py`: `RUNTIMES` (line ~56), `_child_env(extra)` (~305), `run` subparser (~780) | add `--inference` |
| Command routing | `scripts/along_exec.py` command table (~328, e.g. `"config": handle_config_command`) | add `"inference"` |

### Config section (added to schema, validator and example)

```yaml
inference:
  default: local
  endpoints:
    local:
      base_url: http://127.0.0.1:8080        # no trailing /v1; Along appends per API
      model: local                           # name runtimes send; the server maps it to the loaded model
      context: 131072
      apis: [openai-chat, openai-responses, anthropic-messages]
      api_key_env: LLAMA_LOCAL_API_KEY       # variable NAME; value in ~/.along/.env or the environment; optional
      health_path: /health
      ensure: ["powershell", "-NoProfile", "-File", "D:/Tools/LlamaCPP/ensure.ps1", "qwen35-9b"]
      ensure_timeout: 300
```

Validation (`_validate_inference`): `default` names an existing endpoint; endpoint names match
`^[a-z0-9][a-z0-9_-]*$`; `base_url` is `http(s)://`; `model` non-empty string; `context` positive int;
`apis` non-empty subset of `{openai-chat, openai-responses, anthropic-messages}`; `ensure` absent or a
non-empty list of strings (no shell string); `ensure_timeout` positive number (default 300);
`health_path` starts with `/` (default `/health`). A literal `api_key:` is already refused by the guard.

`ensure` is an argv list run without a shell. Its stdout may carry one JSON object on its last non-empty
line (`base_url`, `model`, `context`, `apis`, `profile`) that overrides the static fields for this run, so
the launcher can report the real context of the loaded profile. Anything else on stdout is ignored;
stderr is kept for the error message.

### Runtime mapping (one function: `inference.runtime_launch(runtime, endpoint, env_map) -> Launch`)

`Launch` = `env` (non-secret values), `secret_env` (target var -> value, never printed or persisted),
`secret_refs` (target var -> source var name, for printing), `args` (argv to append), `model`.
When `api_key_env` is absent or unset, the key is the non-secret placeholder `local-no-key`
(llama-server without `--api-key` accepts any key).

| Runtime | API needed | `env` / `secret_env` | `args` / `model` |
| :--- | :--- | :--- | :--- |
| `claude` | `anthropic-messages` | `ANTHROPIC_BASE_URL=<base_url>`, secret `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY=""`, `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL`, `ANTHROPIC_DEFAULT_HAIKU_MODEL`, `ANTHROPIC_SMALL_FAST_MODEL`, `CLAUDE_CODE_SUBAGENT_MODEL` (all = model), `CLAUDE_CODE_MAX_CONTEXT_TOKENS=<context>`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, `API_TIMEOUT_MS=600000` | model |
| `codex` | `openai-responses` | key stays in its own variable (Codex reads `env_key` by name); when `api_key_env` is absent, `ALONG_LOCAL_INFERENCE_KEY=local-no-key` is set and used as `env_key` | `-c model_provider="along-local"`, `-c model_providers.along-local.name="along-local"`, `-c model_providers.along-local.base_url="<base_url>/v1"`, `-c model_providers.along-local.wire_api="responses"`, `-c model_providers.along-local.env_key="<name>"`, `-c model_context_window=<context>`; model |
| `opencode` | `openai-chat` | `OPENCODE_CONFIG_CONTENT` = JSON with provider `along-local` (`npm: @ai-sdk/openai-compatible`, `options.baseURL: <base_url>/v1`, `options.apiKey: "{env:<name>}"`, `models.<model>.limit.context`), `model: "along-local/<model>"` | model `along-local/<model>` |
| `pi` | `openai-chat` | `OPENAI_BASE_URL=<base_url>/v1`, secret `OPENAI_API_KEY` | model; row kept only if Step 2 confirms Pi honours `OPENAI_BASE_URL` with a custom model, otherwise refused like the next row and a `bug`/`feat` issue is filed |
| `antigravity`, `deepseek`, `generic`, others | - | refused: `InferenceUnsupported` -> CLI exit 2 "runtime <r> has no custom endpoint support" | - |

A runtime whose API is not in `apis` is refused with exit 2 naming the missing API.

The Claude and Codex rows are proven by the operator scripts `claude-local.ps1` / `codex-local.ps1`
(`codex-local.ps1` uses exactly the `-c model_provider...` form) and the spike's Claude ACP runs. The
OpenCode `{env:...}` substitution and the `OPENCODE_CONFIG_CONTENT` variable are checked against the
installed OpenCode (2.4.x) before coding that row; if either is missing, the row writes a temp config file
and passes `OPENCODE_CONFIG=<path>` instead.

## Steps

### Step 1: Launcher folder `D:\Tools\LlamaCPP` (outside the repo)
- **Owner**: Host tooling (`D:\Tools\LlamaCPP` only; no repo files).
- Find exact file names via the Hugging Face API before downloading
  (`https://huggingface.co/api/models/unsloth/<repo>/tree/main`), then download with
  `https://huggingface.co/unsloth/<repo>/resolve/main/<file>` into `models\`:

  | Repo | File | Size |
  | :--- | :--- | :--- |
  | `Qwen3.5-9B-GGUF` | `Qwen3.5-9B-UD-Q4_K_XL.gguf` | ~5.6 GiB |
  | `Qwen3.5-4B-GGUF` | `Qwen3.5-4B-Q4_K_M.gguf` | ~2.6 GiB |
  | `gemma-4-E2B-it-GGUF` | `gemma-4-E2B-it-Q4_K_M.gguf` | ~2.9 GiB |

  If a name differs, take the closest Q4 variant and record it in the issue. Downloads run in the
  background; check sizes after.
- `config.ps1` profiles (same structure as the existing `qwen38`/`gemma4` entries):
  - `qwen35-9b`: GPU (all layers), ctx 131072, `--cache-type-k q8_0 --cache-type-v q8_0`, reasoning off,
    low temperature; the default for tests.
  - `qwen35-4b`, `gemma4-e2b`: CPU (`-ngl 0`), `--threads` from the physical core count, ctx 32768.
  - `start-qwen35-9b.cmd`, `start-qwen35-4b.cmd`, `start-gemma4-e2b.cmd` like the existing `start-*.cmd`.
- Machine-specific values (`ApiKey`, `DefaultProfile`, per-profile `NCpuMoe`) move to `config.local.ps1`,
  dot-sourced by `config.ps1` when present; `config.local.example.ps1` beside it; `.gitignore` with `bin/`,
  `models/`, `run/`, `config.local.ps1`. Do not run `git init` (the operator does that).
- `ensure.ps1 [profile]`: healthy server with the same profile -> no restart; different profile -> stop and
  start; starts via `start-server.ps1`; waits for `/health` = 200 up to 300 s; prints exactly one JSON line on
  stdout (`base_url`, `model`, `context`, `apis`, `profile`); diagnostics on stderr; exit 1 on failure.
- Verify each new profile: one request each to `/v1/chat/completions`, `/v1/messages`, `/v1/responses`
  (curl or `Invoke-RestMethod`); record status and first tokens in the issue.
- Last, after the three profiles pass: remove the `qwen25coder7` profile, `start-qwen25-coder-7b-32k.cmd`
  and `models\qwen2.5-coder-7b-instruct-q4_k_m.gguf` (4.4 GiB). The file deletion is irreversible: ask the
  operator in chat right before deleting, naming the file.
- Exit check: `ensure.ps1 qwen35-9b` twice in a row; the second call returns within a few seconds with the
  same JSON.

### Step 2: `alongkit.inference` and config section
- **Owner**: Core (`scripts/alongkit/inference.py` new, `hostconfig.py`, `config/along-host-config.schema.json`,
  `config/along-host-config.example.yaml`, `tests/test_inference.py` new, `tests/test_hostconfig.py`).
- `hostconfig.py`: `_validate_inference()` per the rules above, wired into `validate_host_config()`;
  `EXAMPLE_TEMPLATE` and the example file get a commented-out `inference:` block; schema describes
  `inference.default` and `inference.endpoints.*` with the same rules.
- `inference.py`:
  - `@dataclass(frozen=True) Endpoint(name, base_url, model, context, apis, api_key_env, health_path,
    ensure, ensure_timeout, source_path)`;
  - `load_endpoints(host=None) -> Dict[str, Endpoint]`, `resolve(name=None) -> Endpoint` (`default` when
    `name` is None; `InferenceNotConfigured` with a hint naming `~/.along/config.yaml` when absent);
  - `health(endpoint, timeout=3) -> bool` (`urllib.request`, no new dependency);
  - `ensure(endpoint) -> Endpoint`: healthy -> return; no `ensure` -> `InferenceUnavailable`; else
    `proc` run of the argv with `ensure_timeout`, parse the last JSON line, poll health every 2 s until the
    timeout, return the endpoint with overrides applied; failure -> `InferenceUnavailable` carrying the
    command's stderr tail (secret values redacted with `telemetry.redactor.Redactor`);
  - `runtime_launch(runtime, endpoint, env_map=None) -> Launch` per the mapping table;
  - errors derive from `AlongError` (same base as `HostConfigError`).
- Before coding the `pi` and `opencode` rows, check the installed CLIs (`pi --help`, `opencode --version`,
  OpenCode docs for `{env:...}` and `OPENCODE_CONFIG_CONTENT`) and record the result in the issue.
- Tests (`tests/test_inference.py`, hermetic, `ALONG_HOME` in a temp dir): validator accepts the example and
  rejects each bad field; `resolve()` default / named / missing; `health()` against a local
  `http.server` on a free port (200, 503, refused); `ensure()` with a fake ensure script (Python file run via
  `sys.executable`) that starts the fake health server, prints noise then a JSON line -> override applied;
  ensure timeout path; ensure non-zero exit -> error with stderr tail; mapping per runtime (exact env keys,
  args, model); API missing -> refused; unsupported runtime -> refused; secret value never appears in
  `repr(Launch)`, `Launch.env` or error messages.

### Step 3: CLI `along inference`
- **Owner**: CLI (`scripts/alongkit/commands/inference.py` new, `scripts/along_exec.py`,
  `scripts/alongkit/commands/__init__.py` if handlers are registered there, `tests/test_inference_cli.py` new,
  `tests/test_subcommand_help.py`, `tests/test_cli_argparse.py`).
- `along inference show [--json]`: every endpoint with all fields, `source` (= config path), `default`
  marker, `api_key_env` name and whether it is set (`set`/`unset`), never the value; health is not probed
  unless `--health`.
- `along inference ensure [<name>] [--json]`: runs `inference.ensure`; prints the resolved endpoint; exit 0 /
  1 (did not come up) / 2 (not configured, bad name).
- `along inference env --runtime <claude|codex|opencode|pi> [<name>] [--format json|sh|ps1] [--no-ensure]`:
  ensures first unless `--no-ensure`; `json` -> `{"env": {...}, "secret_refs": {"ANTHROPIC_AUTH_TOKEN":
  "LLAMA_LOCAL_API_KEY"}, "args": [...], "model": "..."}`; `sh` -> `export K='v'` lines and
  `export ANTHROPIC_AUTH_TOKEN="$LLAMA_LOCAL_API_KEY"` for secrets; `ps1` -> `$env:K = 'v'` and
  `$env:ANTHROPIC_AUTH_TOKEN = $env:LLAMA_LOCAL_API_KEY`; when `args` is non-empty, `sh`/`ps1` print them
  as a final comment line `# args: ...` and a note on stderr. Secret values are never printed; when the
  source variable exists only in `~/.along/.env`, a stderr note says to load it. Exit 2 for a refused
  runtime or missing API.
- Data on stdout, diagnostics on stderr, `--help` on every subcommand (CLI rules).
- Route `"inference"` in `along_exec.py`; add to the help listing; `docs/topic--cli-reference.md` section.
- Tests: each subcommand and format, exit codes 0/1/2, unknown flag -> 2, no secret value in stdout/stderr
  (assert with a sentinel key value), help text present.

### Step 4: Consumers
- **Owner**: Runtime integration (`scripts/alongkit/runner/base.py`, `runner/codex.py`, `commands/ops.py`,
  `orchestrator.py`, `tests/conformance/acp_probe.py`, `tests/conformance/README.md`,
  `tests/support/local_inference.py` new, runner/ops/orchestrator tests).
- `BaseRunner`: new constructor kwarg `inference: Optional[Launch] = None`. `build_env()` applies
  `launch.env` and `launch.secret_env` after the allowlist and after `env_overrides`; `build_command()` appends
  `launch.args` after `merge_args` (not through it: `merge_args` drops a repeated `-c`, and Codex role args
  may already contain `-c`); `self.model` defaults to `launch.model` when no model was given. The dry-run
  payload and any run record show `secret_env` keys with the value `<redacted>`; a test asserts the sentinel
  key never reaches stdout, the dry payload or the run record.
- `along ops <runtime> --inference [<name>]` (`commands/ops.py`): resolve + ensure + `runtime_launch`, pass
  `inference=` to the runner; refused runtime -> exit 2 before any side effect; `--base-url` stays as is and
  is mutually exclusive with `--inference` (exit 2).
- Pipelines: stage option `inference: <name>` (or `true` for the default) handled in `orchestrator.py`
  where `runner_kwargs` are built (~1542-1573) for every runtime that has a mapping; the stage-option
  check (~1595) accepts it for those runtimes and fails fast for others. Ensure runs once per pipeline run
  per endpoint, not per stage.
- ACP probe: `run --inference [<name>]` calls `inference.ensure` and `runtime_launch` for the probe's runtime
  (`claude` / `codex` / `opencode` keys of `RUNTIMES`), merges `env`/`secret_env` into `_child_env(...)` and
  appends `args` to the agent command; `--inference` and `--cmd` are mutually exclusive. README documents it
  in place of the operator-script environment.
- `tests/support/local_inference.py`: `require_local_inference(runtime=None) -> Endpoint` for live tests:
  skips (`unittest.SkipTest`) with a stated reason when `ALONG_LIVE_INFERENCE` is not `1`, no endpoint is
  configured, the runtime is refused, or ensure fails. The default suite never starts a server.
- Tests: runner env/argv with a `Launch` (Claude env keys present, Codex `-c` survive role `-c` args, model
  default); ops `--inference` happy path with a fake endpoint (health server + no ensure), refusal, and
  mutual exclusion; orchestrator stage option accepted/refused; probe argument parsing.

### Step 5: Verification on this machine, docs
- **Owner**: Verification & docs.
- With `qwen35-9b` up via `along inference ensure`:
  - `along inference env --runtime claude --format ps1` and `--runtime codex --format json` outputs checked
    by hand;
  - ACP probe through `--inference local`: `claude` scenarios `create` and `deny`, `opencode` `create`,
    `codex` `status` (Codex hooks are tracked separately in `bug--codex-hooks-not-enforced`);
  - one `along ops claude --inference --dry-run` and one real short run.
  Results recorded in the issue. Fixtures are not re-committed unless they change the spike's findings.
- Live tests run once with `ALONG_LIVE_INFERENCE=1`; default suite run without it.
- Docs: new `docs/topic--local-inference.md` (config section, ensure contract with the JSON line, runtime
  mapping table, secrets handling, model guidance: 9B dense for agent loops, CPU micro models for plumbing
  smoke tests, chat-template caveat), links from `docs/topic--setup-and-workflow.md` and
  `docs/topic--multi-runtime-orchestration.md`; `docs/topic--cli-reference.md`; `CHANGELOG.md` Unreleased;
  `docs/INDEX.md` via the KB sync, not by hand.

## Verification Plan
- Per step: `ALONG_TEST_MODE=affected python .along/scripts/test.py <changed files> -q`.
- Step gates: Step 2 `tests/test_inference.py` + `tests/test_hostconfig.py`; Step 3 `tests/test_inference_cli.py`,
  `tests/test_subcommand_help.py`, `tests/test_cli_argparse.py`; Step 4 runner/ops/orchestrator tests and
  `tests/test_acp_probe_logger.py`, plus `tests/test_alongkit.py` (helpers live in alongkit).
- Before wrap: one full run `python .along/scripts/test.py -q`.
- Secret check before wrap: a test sentinel key appears in no stdout, dry payload, run record, error message
  or fixture (`grep` the fixtures and `.along/` run records for the sentinel).
- Live checks of Steps 1 and 5 recorded in the issue.

## Requirement -> Step map
- REQ-1 (config section, secrets by name) -> Step 2
- REQ-2 (`along inference ensure`) -> Steps 1 (`ensure.ps1`), 2, 3
- REQ-3 (`along inference env`, exit 2 on missing API) -> Steps 2, 3
- REQ-4 (`along inference show`, no secret values) -> Step 3
- REQ-5 (ACP probe `--inference`) -> Step 4, verified in Step 5
- REQ-6 (live tests skip with a reason) -> Step 4
- REQ-7 (launcher folder) -> Step 1

## Risks
- Chat-template errors on Claude Code tool content (seen in the spike's subagent run on Qwen3.8: "Unexpected
  item type in content"): checked in Step 5 with Qwen3.5-9B; a patched template goes in the launcher folder,
  not in Along.
- CPU micro models are too slow or weak for agent loops: they are for plumbing smoke tests; the 9B is the
  test default.
- Runtime CLIs change provider flags or variables: the mapping is pinned to the versions checked in Step 2
  and covered by tests on generated env/argv.
- Secrets leaking through dry-run output or run records: `secret_env` is a separate field, masked on output,
  with a sentinel test.
- `merge_args` dropping Codex `-c`: inference args are appended after merging; tested.
- Deleting the Qwen2.5-Coder file is irreversible: last in Step 1, after the operator confirms in chat.

## Revision 2 (2026-12-15T16:44:59Z, along plan revise)

Reason: Align plan with along run CLI command, LLMHost folder rename, and verified Pi/Qwen3.5 findings

### Revision 3 corrections (applied during execution)
- Host launcher directory renamed from `D:\Tools\LlamaCPP` to `D:\Tools\LLMHost`, authorized under `[gate: multi-root-workspace-and-containment]` via `~/.along/config.yaml`.
- CLI execution command corrected from `along ops` to `along run` (`scripts/along_exec.py` routes `"run"` -> `scripts/alongkit/commands/ops.py` `handle_run_command`).
- Empirical check confirmed `pi 1.8.0` ignores `OPENAI_BASE_URL` for custom models; `pi` is refused with `InferenceUnsupported` and `feat--pi-custom-endpoint-support` filed.
- Patched Qwen3.5 template (`models\qwen3.5-chat-template.jinja`) handles mid-conversation `system`/`developer` messages.
