---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-20
slug: interactive-harness-inference-launch
agent: antigravity
branch: main
commit: 4a76b517
summary: Added along inference launch for interactive claude, codex, opencode, pi, and dsh sessions with shared scrub_host_agent_env, verified CLI argv, isolated temp homes, dry-run secret redaction, hermetic tests, and docs.
issues_advanced: []
issues_completed: [feat--interactive-harness-inference-launch]
decisions: []
files: [.along/ISSUES/feat--interactive-harness-inference-launch.md, .along/ISSUES/feat--interactive-harness-inference-launch/plan.md, docs/topic--cli-reference.md, docs/topic--local-inference.md, scripts/alongkit/commands/inference.py, scripts/alongkit/inference.py, scripts/alongkit/runtime_home.py, tests/conformance/acp_probe.py, tests/test_inference_cli.py, tests/test_inference_launch.py]
---

# Session: Interactive harness inference launch

## Summary
Added along inference launch for interactive claude, codex, opencode, pi, and dsh sessions with shared scrub_host_agent_env, verified CLI argv, isolated temp homes, dry-run secret redaction, hermetic tests, and docs.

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

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: interactive-harness-inference-launch
- 2026-12-20T17:10:30Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T17:11:37Z step 1: pending -> in-progress
- 2026-12-20T17:13:38Z plan recorded: revision 2 (along plan revise): Step 1 verified opencode v2.4.2 rejects -m/--model and dsh 0.2.2-rc.5 requires --profile web without --model
- 2026-12-20T17:13:42Z step 1: in-progress -> passed
- 2026-12-20T17:13:47Z step 2: pending -> in-progress
- 2026-12-20T17:14:25Z edit scripts/alongkit/inference.py
- 2026-12-20T17:14:26Z edit scripts/alongkit/runtime_home.py
- 2026-12-20T17:14:28Z edit tests/conformance/acp_probe.py
- 2026-12-20T17:14:29Z edit tests/test_inference_launch.py
- 2026-12-20T17:14:56Z step 2: in-progress -> passed
- 2026-12-20T17:15:04Z step 3: pending -> in-progress
- 2026-12-20T17:15:45Z edit scripts/alongkit/commands/inference.py
- 2026-12-20T17:15:46Z edit tests/test_inference_launch.py
- 2026-12-20T17:15:47Z edit tests/test_inference_cli.py
- 2026-12-20T17:16:27Z step 3: in-progress -> passed
- 2026-12-20T17:16:31Z step 4: pending -> in-progress
- 2026-12-20T17:16:45Z edit docs/topic--cli-reference.md
- 2026-12-20T17:16:46Z edit docs/topic--local-inference.md
- 2026-12-20T17:17:03Z edit .along/ISSUES/feat--interactive-harness-inference-launch.md
- 2026-12-20T17:17:14Z step 4: in-progress -> passed
- 2026-12-20T17:17:45Z edit .along/ISSUES/feat--interactive-harness-inference-launch/plan.md
- 2026-12-20T17:21:32Z test FAIL (Wrap Quality Gate)
- 2026-12-20T17:42:49Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: Verify interactive flags per harness

VERDICT: PASS

##### Observed CLI Facts (2026-12-20, Windows host)

1. `claude` (`2.1.346 (Claude Code)`):
   - Starts an interactive session by default without a prompt argument.
   - Model override flag: `--model <model>` (also supports `--effort <level>`).
   - Interactive argv: `[binary]` (+ `["--model", model_override]` when overridden).

2. `codex` (`codex-cli 0.178.0`):
   - Starts the interactive CLI when no subcommand is given.
   - Model flag: `-m, --model <MODEL>`.
   - Hook trust flag: `--dangerously-bypass-hook-trust` is present in BOTH top-level `codex --help` and `codex exec --help`.
   - Interactive argv: `[binary, "-m", model, *launch.args, "--dangerously-bypass-hook-trust"]` (gated by probing `[binary, "--help"]` once, cached; raises `InferenceUnsupported` if absent).

3. `opencode` (`opencode v2.4.2`):
   - Starts the interactive TUI with no subcommand.
   - Top-level `opencode` rejects BOTH `-m` and `--model` (`Unrecognized flag: -m in command opencode`, `Unrecognized flag: --model in command opencode`). Only `opencode mini` and `opencode run` accept `-m/--model`.
   - Top-level `opencode` accepts `--standalone` (private server instead of background service, ensuring `OPENCODE_CONFIG_CONTENT` from child env is read). `opencode service status` reported `stopped`.
   - Interactive argv: `[binary, "--standalone"]` with `OPENCODE_CONFIG_CONTENT` carrying `"model": "along-local/<model>"` and `"small_model": "along-local/<model>"`. Model override updates the JSON copy in child env in `_handle_launch`.

4. `pi` (`1.8.0`):
   - Starts the interactive TUI by default without a prompt argument.
   - Model flags: `--provider <name>` (help confirms: "requires --model") and `--model <pattern>`.
   - Interactive argv: `[binary, "--provider", "along-local", "--model", model]` with isolated temp `PI_CODING_AGENT_DIR`.

5. `dsh` (`0.2.2-rc.5` at `C:\Users\Borodaev\AppData\Local\Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd`):
   - Bare `dsh` fails with `error: --profile <name> is required`.
   - `--model` is rejected on both `--profile headless` and `--profile web` (`error: unknown option '--model'`).
   - `--profile tui` does not exist (`profile "tui" does not exist`). Installed profiles under `~/.dsh/profiles`: `desktop` (Electron-only error) and `headless` (one-shot).
   - Built-in `--profile web` (`Serve the DeepSeek Harness browser UI`) is the only shipped terminal-launched interactive profile; attaches to terminal stdio until Ctrl+C.
   - Interactive argv: `[binary, "--profile", "web"]` with `DEEPSEEK_*` env vars (model override updates `DEEPSEEK_MODEL` in child env in `_handle_launch`). Runtime JS consumption of `DEEPSEEK_BASE_URL`/`DEEPSEEK_MODEL` remains pending parent Order 19 Step B2 live smoke.

##### Plan Deviations Absorbed via `along plan revise`
- `opencode`: use `[binary, "--standalone"]` instead of `[binary, "-m", "along-local/<model>"]` (v2.4.2 rejects `-m`/`--model` at top level).
- `dsh`: use `[binary, "--profile", "web"]` instead of `[binary, "--model", <model>]` (0.2.2-rc.5 requires `--profile`, ships no `tui` profile, and rejects `--model`).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [no repo source files modified in Step 1]
- Automated Tests: SKIPPED (Step 1 is read-only CLI flag verification)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: SKIPPED (no source changes in Step 1)
- Documentation Parity: SKIPPED (docs updated in Step 4)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 Review: Library pieces (REQ-1, REQ-3, REQ-4)

VERDICT: PASS

##### Checks
- Files modified/added:
  - `scripts/alongkit/inference.py`: moved `PARENT_SESSION_VARS`, `HOST_AGENT_VAR_PREFIXES`, `HOST_AGENT_VARS`, `PROVIDER_KEY_VARS`, added `scrub_host_agent_env`, `supports_codex_interactive_hook_trust`, `interactive_argv`, exported in `__all__`. Did not touch `prepare_launch()`, `runtime_launch()`, or `ROUTING_SCRUB_VARS`.
  - `scripts/alongkit/runtime_home.py`: added `needs_home()` and `prepare_for()`, exported in `__all__`. Did not touch `prepare_codex_home()` or `prepare_pi_home()`.
  - `tests/conformance/acp_probe.py`: removed duplicate constants and `_is_host_agent_var()`; `_child_env()` delegates to `along_inference.scrub_host_agent_env(os.environ)`.
  - `tests/test_inference_launch.py`: added `TestInteractiveArgv`, `TestScrubHostAgentEnv`, `TestRuntimeHomeDispatch` using `hermetic` helpers and unique module-level helper names (`_inf_launch_endpoint`, `_inf_launch_for`).
- Automated test result: `Ran 130 tests in 6.294s` -> `OK` (`tests/test_inference_launch.py`, `tests/test_acp_probe_logger.py`, `tests/test_runtime_home.py`, `tests/test_alongkit.py`, `tests/test_zz_hermetic_suite.py`). Quality gates clean.
- Existing `tests/test_acp_probe_logger.py` passed unchanged.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py, 130 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-3, REQ-4]
- Blast Radius: EXECUTED (PASS) [see graph-impact output in session log]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 Review: `along inference launch` (REQ-1, REQ-2, REQ-5)

VERDICT: PASS

##### Checks
- Files modified:
  - `scripts/alongkit/commands/inference.py`: added `launch` subcommand to `build_parser()`, `_print_help()`, `_subparser_for()`, `handle_inference_command()`, plus `_apply_launch_model_override()` and `_handle_launch()`. Preserved fixed child-env ordering: copy `os.environ` -> drop `ROUTING_SCRUB_VARS` -> `scrub_host_agent_env()` -> set temp runtime home (`CODEX_HOME` / `PI_CODING_AGENT_DIR`) -> `launch.env` -> `launch.secret_env`. Dry run skips `ensure`, temp dir creation, and `run_passthrough`, prints redacted JSON passed through `scrub_literal_secrets()`. Interrupt returns `130` after temp-home cleanup.
  - `tests/test_inference_launch.py`: added `TestLaunchCommand` covering all five runtimes passing secret only in child env, session/login var scrubbing, wire-API refusal (exit 2), unavailable endpoint (exit 1), missing binary (exit 1), missing default endpoint (exit 2), dry run never ensuring or calling `mkdtemp`, temp home cleanup (normal + `KeyboardInterrupt`), child exit code propagation, and `--model` override env updates for `opencode` and `dsh`.
  - `tests/test_inference_cli.py`: added `test_help_lists_launch`.
- Automated test result: `Ran 173 tests in 23.691s` -> `OK` (`tests/test_inference_launch.py`, `tests/test_inference_cli.py`, `tests/test_inference.py`, `tests/test_acp_probe_logger.py`, `tests/test_runtime_home.py`, `tests/test_alongkit.py`, `tests/test_zz_hermetic_suite.py`). Quality gates clean.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py, 173 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-5]
- Blast Radius: EXECUTED (PASS) [graph-impact on commands/inference.py]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Step 4 Review: Docs and live smoke

VERDICT: PASS

##### Checks
- Files modified:
  - `docs/topic--cli-reference.md`: updated `updated: 2026-12-20`, fixed stale `along inference env` runtime list (`pi` and `dsh` supported), documented `along inference launch <runtime> [<endpoint>]`, verified per-harness interactive argv, dry-run JSON payload, child-env hygiene, and exit codes.
  - `docs/topic--local-inference.md`: added `dsh` to overview and runtime mapping table, documented `along inference launch`, `interactive_argv()`, `scrub_host_agent_env()` single source of truth shared with `tests/conformance/acp_probe.py`, `runtime_home.needs_home()` / `prepare_for()`, verified per-harness argv, dry-run guarantees, and exit codes.
  - `.along/ISSUES/feat--interactive-harness-inference-launch.md`: marked all 5 Acceptance Criteria closed with note on deferred interactive live smoke.
- Knowledge Base sync: `python scripts/along_kb_sync.py` and `python scripts/along_kb_sync.py --check` both exited `0` (832 relative Markdown links verified on disk).
- Live smoke status: pending parent `feat--harness-config-only-routing` Step B2 (manual interactive TUI prompt test against a running local endpoint, explicitly scheduled there in `plan.md`).
- Lint and sanitize executed before marking Step 4 passed; full-suite gate runs via `along wrap`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: PENDING (`along wrap` full-suite gate runs next; Step 2 = 130 passed, Step 3 = 173 passed)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3, REQ-4, REQ-5]
- Blast Radius: EXECUTED (PASS) [graph-impact run on inference.py and commands/inference.py]
- Documentation Parity: EXECUTED (PASS) [docs/topic--cli-reference.md, docs/topic--local-inference.md, along_kb_sync.py --check]
- Clean Typography: EXECUTED (PASS) [verified via along lint / along sanitize]
