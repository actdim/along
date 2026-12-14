# Plan: Host local inference endpoint

Execution Mode: Role-Based

## Scope & Architecture

Along gets one host-level description of "the local model of this machine" in `~/.along/config.yaml`
(file introduced by `debt--unified-host-config-yaml`, which this issue waits for) and knows by itself how
to point each supported runtime at it. How the server is started is the host's business: Along runs the
configured `ensure` command and checks health. The operator's launcher folder `D:\Tools\LlamaCPP` is
reworked as the first provider of that contract, outside this repository.

### Config section

```yaml
inference:
  default: local
  endpoints:
    local:
      base_url: http://127.0.0.1:8080
      model: local                     # name runtimes send; the server maps it to the loaded model
      context: 131072
      apis: [openai-chat, openai-responses, anthropic-messages]
      api_key_env: LLAMA_LOCAL_API_KEY # value lives in ~/.along/.env or the environment
      health_path: /health
      ensure: ["powershell", "-NoProfile", "-File", "D:/Tools/LlamaCPP/ensure.ps1", "qwen35-9b"]
      ensure_timeout: 300
```

`ensure` is an argv list (no shell). Its stdout may carry one JSON object
(`base_url`, `model`, `context`, `apis`) that overrides the static fields for this run, so the launcher
can report the real context of the loaded profile.

### Runtime mapping (one function, `inference.runtime_launch(runtime, endpoint)`)

| Runtime | Wire API needed | What Along sets |
| :--- | :--- | :--- |
| Claude Code (CLI, `claude-agent-acp`) | `anthropic-messages` | `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL` and the default opus/sonnet/haiku/subagent model vars, `CLAUDE_CODE_MAX_CONTEXT_TOKENS`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, `API_TIMEOUT_MS` |
| Codex (CLI, `codex-acp`) | `openai-responses` | `-c model_provider=along-local`, `-c model_providers.along-local.{name,base_url,wire_api=responses,env_key}`, `-c model_context_window`, `-m <model>`; key in the named env var |
| OpenCode (CLI, `opencode acp`) | `openai-chat` | `OPENCODE_CONFIG_CONTENT` with an `along-local` provider (`@ai-sdk/openai-compatible`, `baseURL`, `apiKey` from env) and `model: along-local/<model>` |
| Pi | `openai-chat` | `OPENAI_BASE_URL`, `OPENAI_API_KEY`, model flag |
| Antigravity, DeepSeek harness, Cursor, Kimi | - | refused with exit 2 ("no custom endpoint support"), not guessed |

The exact variables and flags are checked against the installed CLI versions (Claude Code 2.1.x,
Codex, OpenCode 2.4.2) before coding each row; the Claude and Codex rows are already proven by the
operator's `claude-local.ps1` / `codex-local.ps1` and the spike's Claude runs.

## Steps

### Step 1: Launcher folder `D:\Tools\LlamaCPP` (outside the repo)
Session opened with `along start host-local-inference-endpoint --allow-root D:\Tools\LlamaCPP`.
- Download into `models\` (unsloth GGUF, Hugging Face): `Qwen3.5-9B-UD-Q4_K_XL.gguf` (5.6 GiB),
  `Qwen3.5-4B-Q4_K_M.gguf` (2.6 GiB), `gemma-4-E2B-it-Q4_K_M.gguf` (2.9 GiB). Total about 11 GiB; D: has
  65 GB free.
- Profiles in `config.ps1`: `qwen35-9b` (GPU, ctx 131072, KV q8_0, reasoning off, low temperature; the
  default for tests), `qwen35-4b` and `gemma4-e2b` (CPU: `-ngl 0`, threads from the core count, ctx
  32768). `start-*.cmd` for each.
- Remove the `qwen25coder7` profile, `start-qwen25-coder-7b-32k.cmd` and the model file
  `models\qwen2.5-coder-7b-instruct-q4_k_m.gguf` (4.4 GiB), as the operator asked.
- Machine-specific values (`ApiKey`, `DefaultProfile`, per-profile `NCpuMoe`) move to `config.local.ps1`,
  dot-sourced if present, with `config.local.example.ps1` beside it; `.gitignore` for `bin/`, `models/`,
  `run/`, `config.local.ps1`.
- `ensure.ps1 [profile]`: idempotent (healthy -> no restart unless a different profile is requested),
  starts via `start-server.ps1`, prints only one JSON line on stdout (`base_url`, `model`, `context`,
  `apis`, `profile`), diagnostics on stderr, exit code non-zero on failure.
- Verify each profile with one chat request on `/v1/chat/completions`, one on `/v1/messages` and one on
  `/v1/responses`.

### Step 2: `alongkit.inference` and config section
- `scripts/alongkit/inference.py`: typed endpoint model loaded from `hostconfig` (`inference:` section and
  schema entry), `health()`, `ensure(name)`, `runtime_launch(runtime, endpoint) -> (env, extra_args)`,
  secret resolution through `envcfg` (never printed, redacted in errors).
- Hermetic tests `tests/test_inference.py`: a local HTTP health server on a free port, a fake ensure
  script, mapping per runtime, refusals, `ensure` JSON override, timeout path.

### Step 3: CLI
- `along inference show [--json]`, `along inference ensure [<name>]`,
  `along inference env --runtime <r> [<name>] [--format json|sh|ps1]` in
  `scripts/alongkit/commands/inference.py`, routed in `scripts/along_exec.py`; exit codes 0/1/2 per CLI rules.
- `docs/topic--cli-reference.md` updated; tests for argument errors and output formats.

### Step 4: Consumers
- Runners (`runner/claude.py`, `codex.py`, `opencode.py`, `pi.py`): an `--inference <name>` option on
  `along ops` / orchestration stages merges `runtime_launch` output into `build_env()` / argv; the
  existing `--base-url` stays for OpenCode and Pi.
- ACP probe: `tests/conformance/acp_probe.py run --inference <name>` replaces the operator-script
  environment; README updated.
- Live-model tests: a shared helper `tests/support/local_inference.py` (`require_local_inference()`)
  calls `ensure`; skips with a reason when no endpoint is configured or it does not come up. The default
  suite never starts a server.

### Step 5: Verification on this machine and docs
- ACP probe through `--inference local` with `qwen35-9b`: Claude Code `create` and `deny`, OpenCode
  `create`; Codex `status` (its hooks are a separate bug). Fixtures are not re-committed unless they
  change the spike's findings.
- Docs: new `docs/topic--local-inference.md` (config, ensure contract, runtime mapping, model guidance:
  9B dense for agents, micro models for CPU smoke), links from setup docs; `CHANGELOG.md`.

## Verification Plan
- Unit and CLI tests per step; verify policy `tests: affected` while iterating, full suite before wrap.
- Live checks in Steps 1 and 5 recorded in the issue.

## Requirement -> Step map
- REQ-1 -> Step 2
- REQ-2 -> Steps 1 (`ensure.ps1`), 2, 3
- REQ-3 -> Steps 2, 3
- REQ-4 -> Step 3
- REQ-5 -> Step 4
- REQ-6 -> Step 4
- REQ-7 -> Step 1

## Risks
- Claude Code tool content types the chat template does not handle (seen in the spike's subagent run on
  Qwen3.8): checked per model in Step 5; a patched template goes in the launcher folder, not in Along.
- CPU micro models are too slow or too weak for agent loops: they are for smoke tests of the plumbing;
  the 9B is the test default.
- Runtime CLIs change their provider flags: mapping rows are pinned to tested versions and covered by
  tests on the generated env/argv.
- Deleting the Qwen2.5-Coder model file is irreversible: done last in Step 1, after the new profiles work.
