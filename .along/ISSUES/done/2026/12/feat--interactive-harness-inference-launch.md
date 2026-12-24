---
protocol: along
protocol_version: "4.9.1"
slug: interactive-harness-inference-launch
type: feat
status: done
completed: 2026-12-20
priority: medium
created: 2026-12-16
updated: 2026-12-20
agent: antigravity
tags: [inference, cli, runner, local-llm]
blocked_by: [feat--pi-custom-endpoint-support, bug--codex-acp-headless-gaps]
related: [feat--host-local-inference-endpoint, feat--pi-custom-endpoint-support, debt--compose-style-env-references, feat--explicit-runtime-config-and-cli]
parent: feat--harness-config-only-routing
plan_status: approved
---

# Interactive harness launch (claude, codex, opencode, dsh, pi) against host inference endpoints

## Problem
`alongkit.inference` (`feat--host-local-inference-endpoint`) lets host operators declare local or private endpoints in `~/.along/config.yaml` (`inference.endpoints.<name>`) with health probing, `ensure` startup scripts, `.env` secret resolution, and wire-API checks (`anthropic-messages`, `openai-responses`, `openai-chat`). However, launching the interactive coding harnesses against those endpoints has four gaps:

1. **Headless-only `along run` execution**: `along run <rt> --inference [<name>]` (`scripts/alongkit/commands/ops.py`) invokes `BaseRunner.execute_run()`, which runs one-shot headless commands (`claude -p --output-format json --dangerously-skip-permissions`, `codex exec --json`, `opencode run --format json`) with `--brief` instead of opening an interactive TUI session in the repository working directory.
2. **Manual/incomplete shell env workflow**: `along inference env --runtime <rt>` (`scripts/alongkit/commands/inference.py`) only prints shell snippets. While `claude` and `opencode` can be started manually after evaluating the printed env, `codex` still requires manually copying six `-c model_provider=along-local ...` CLI flags printed as a comment (`# args: ...`). External server wrappers such as `D:\Tools\LLMHost` manage the model server lifecycle (`ensure`) but know nothing about Along's `~/.along/config.yaml`, `.env` secrets, per-runtime wire APIs, or project context.
3. **Incomplete harness coverage (`dsh`, `pi`)**:
   - `dsh` (`DeepSeekHarnessRunner`, `scripts/alongkit/runner/deepseek.py`) is not registered in `inference.RUNTIME_API_MAP` or `RUNTIME_ALIASES` and sets `supports_base_url = False`, even though its `RUNTIME_ENV_ALLOW` includes `DEEPSEEK_BASE_URL`, `DEEPSEEK_API_KEY`, and `DEEPSEEK_MODEL`.
   - `pi` (`PiRunner`, `scripts/alongkit/runner/pi.py`) raises `InferenceUnsupported` because installed `pi` ignores `OPENAI_BASE_URL` for custom models (tracked separately in `feat--pi-custom-endpoint-support` via `PI_CODING_AGENT_DIR/models.json`).
4. **`--dry-run` triggers live `ensure`**: In `scripts/alongkit/commands/ops.py`, `along run <rt> --inference --dry-run` skips `preflight_runtime()` but calls `inference.ensure(ep)` beforehand, launching the inference server even during a dry run.

## Solution Options

### 1. Command Surface (Shared Entrypoint, No Per-Harness Script Sprawl)
- **Option 1A - Dedicated subcommand `along inference launch <runtime> [<endpoint>] [options] [-- <extra-args...>]`**:
  - Pros: Clean separation between headless supervised runs (`along run`) and human interactive harness sessions (`along inference launch`); does not require `--adhoc` or `--brief`.
  - Cons: Duplicates `--model`, `--effort`, `--binary`, and `--dry-run` flag parsing already present in `commands/ops.py` unless shared via a common helper.
- **Option 1B - Interactive flag `along run <runtime> --interactive --inference [<endpoint>]` (or `along run <runtime> -I ...`)**:
  - Pros: Reuses `along run` binary resolution, `preflight_runtime`, `--model`, `--effort`, `--binary`, `--issue`, `--adhoc`, `--dry-run`, and `-- <extra-args...>`.
  - Cons: `along run` today assumes a `BaseRunner` headless invocation returning JSON `RunResult` with usage/exit code; interactive mode must bypass JSON stdout parsing and passthrough stdio directly.
- **Option 1C (Recommended) - Unified `launch_interactive(...)` helper wired into `along inference launch <runtime>` (and optionally aliased via `along run <runtime> --interactive`)**:
  - Keeps one shared implementation in `alongkit.inference` / `commands/inference.py` covering `ensure` -> `runtime_launch` -> stdio passthrough (`proc.run_passthrough` or `subprocess.run` without capture) -> temp-dir cleanup, while `along run --interactive` can delegate to the same helper.

### 2. Per-Harness Interactive Wiring on Top of `alongkit.inference`
Build on `debt--compose-style-env-references` (`api_key: "${VAR}"` syntax) and `feat--pi-custom-endpoint-support`:
- **`claude`**: Run `claude` interactively with `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN` (from `secret_env`), `ANTHROPIC_API_KEY=""`, `ANTHROPIC_MODEL` + family/subagent model vars, `CLAUDE_CODE_MAX_CONTEXT_TOKENS`, and optional `--model`/`--effort`; omit `-p`, `--output-format json`, `--no-session-persistence`, and `--dangerously-skip-permissions`.
- **`codex`**: Run `codex` interactively (no `exec --json ... -`) with `-m <model>` and `Launch.args` (`-c model_provider=along-local`, `base_url=<base_url>/v1`, `wire_api=responses`, `env_key=...`, `model_context_window=...`) plus child env carrying only the named key var.
- **`opencode`**: Run `opencode` interactively (no `run --format json`) with `OPENCODE_CONFIG_CONTENT` and `-m along-local/<model>` plus key env var.
- **`pi`**: Reuse `feat--pi-custom-endpoint-support` to generate a run-scoped temp `PI_CODING_AGENT_DIR/models.json` (never mutating `~/.pi/agent/models.json`), launch interactive `pi --provider <id> --model <model>`, and clean up the temp dir after exit.
- **`dsh`**: Verify `dsh` CLI's supported base URL / wire API / flags (`DEEPSEEK_BASE_URL`, `DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL`, `-m`), register `dsh` / `deepseek` in `inference.RUNTIME_API_MAP` and `RUNTIME_ALIASES`, and map `Launch.env`/`Launch.secret_env` accordingly (or refuse cleanly if a declared endpoint lacks the wire API `dsh` speaks).

### 3. Dry-Run & Secret Safety
- When `--dry-run` is passed, skip `inference.ensure(ep)` (still resolve config and build `Launch`), print the exact argv and `Launch.redacted_env()` without starting the server or exposing `secret_env` values.
- Keep host environment scrubbing (`_HOST_AGENT_VARS` / session hygiene where applicable) and never mutate global user configs (`~/.claude`, `~/.codex/config.toml`, `~/.pi/agent`).

## Requirements
- REQ-1: Along MUST provide a single CLI command to launch `claude`, `codex`, `opencode`, `dsh`, and `pi` interactively in `cwd` targeting a configured `~/.along/config.yaml` inference endpoint (`default` when omitted).
- REQ-2: Before launching (unless `--dry-run` is set), the command MUST probe and `ensure` the target endpoint, fail with a non-zero exit code if the endpoint lacks the runtime's required wire API or fails health checks, and inject `Launch.secret_env` only into the spawned child process environment.
- REQ-3: Interactive launches MUST omit headless-only automation flags (`-p`, `--output-format json`, `exec --json`, `run --format json`, `--dangerously-skip-permissions`) and attach stdio directly to the terminal.
- REQ-4: `dsh` (`DeepSeekHarnessRunner`) and `pi` (`PiRunner`, coordinating with `feat--pi-custom-endpoint-support`) MUST support custom endpoint resolution in `alongkit.inference` without mutating user-global harness files.
- REQ-5: `--dry-run` on `along run <rt> --inference` and the interactive launcher MUST NOT execute `inference.ensure(ep)` and MUST mask secret values in output.

## Coordination & Open Questions (`2026-12-17`)
- Overlaps directly with REQ-1..REQ-6 of `feat--harness-config-only-routing` (`claude`, `codex`, `opencode`, `dsh`, `pi` config-only routing + `--dry-run` no-`ensure`).
- **Open Question**: Resolve command naming conflict before execution: `feat--harness-config-only-routing` mentions `along <harness> --inference <name>`, while Option 1C above recommends `along inference launch <runtime>` / `along run <runtime> --interactive`. Decide whether to unify both tickets into `feat--harness-config-only-routing`.

Proposed default (2026-12-17, see `plan.md`): one command `along inference launch <runtime> [<endpoint>]`; no top-level per-harness commands, no `along run --interactive` alias; stays a child of `feat--harness-config-only-routing` (`parent:` set), implemented after the parent's Phase A and `feat--pi-custom-endpoint-support`.

## Acceptance Criteria
- [x] Single interactive launch command supports `claude`, `codex`, `opencode`, `dsh`, and `pi` against `~/.along/config.yaml` endpoints with stdio passthrough (hermetic `TestLaunchCommand` green for all five; live interactive TUI smoke against a running local endpoint deferred to parent `feat--harness-config-only-routing` Step B2 per plan).
- [x] `along inference env` and `along run --inference` support `dsh` and `pi` (`feat--pi-custom-endpoint-support` closed as `done`; `dsh` mapping delivered in parent Phase A).
- [x] `--dry-run` prints redacted command/env without invoking `ensure` or starting the inference server.
- [x] Hermetic tests cover command construction, wire-API refusal, temp `PI_CODING_AGENT_DIR` cleanup, secret redaction, and `--dry-run` not calling `ensure`.
- [x] Docs (`docs/topic--local-inference.md`, `docs/topic--cli-reference.md`) updated and `python .along/scripts/test.py -q` passes.
