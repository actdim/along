# Plan: `along inference launch <runtime>` - interactive harness sessions on Along inference endpoints

Execution Mode: Role-Based
Order: 21 (child of feat--harness-config-only-routing)
Depends on: feat--harness-config-only-routing Phase A (Order 19: `prepare_launch()`, `ROUTED_RUNTIMES`, `ROUTING_SCRUB_VARS`, `dsh` mapping, dry run without `ensure`), feat--pi-custom-endpoint-support (Order 20: Pi `home_files`, `prepare_pi_home()`), bug--codex-acp-headless-gaps (Order 18: `runtime_home`, isolated `CODEX_HOME` with hooks, hook-trust flag probe)
Touches: `scripts/alongkit/commands/inference.py`, `scripts/alongkit/inference.py`, `scripts/alongkit/runtime_home.py`, `tests/conformance/acp_probe.py`, `tests/test_inference_launch.py` (new), `tests/test_inference_cli.py`, `docs/topic--cli-reference.md`, `docs/topic--local-inference.md`

## Problem & Root Cause (verified in code)

1. **Headless only**: `along run <rt> --inference` (`commands/ops.py` lines 297-470) always goes through `BaseRunner.execute_run()`, which builds headless argv (`claude -p --output-format json`, `codex exec --json ... -`, `opencode run --format json`, `pi -p --mode json --no-session`, `dsh --profile headless --json -`) and parses JSON from captured stdout. There is no stdio passthrough path.
2. **Manual env workflow**: `along inference env` (`commands/inference.py` `_handle_env()`, line 235) only prints shell lines; for Codex the provider flags appear only as a comment `# args: ...` (line 303) that the user must copy.
3. **Harness coverage**: `dsh` and `pi` are handled by the parent's Phase A and by Order 20; this ticket's REQ-4 is satisfied there and only consumed here (ticket text predates that split).
4. **Dry run ensures**: `along run --inference --dry-run` calls `inference.ensure()` (ops.py line 422); fixed in the parent's Phase A (REQ-6 there); this ticket's REQ-5 adds the same guarantee for the new command.
5. **Env hygiene exists only in the probe**: the lists of parent-session and host-agent variables (`_PARENT_SESSION_VARS`, `_HOST_AGENT_VARS`, `_HOST_AGENT_VAR_PREFIXES`, `_is_host_agent_var()`, `tests/conformance/acp_probe.py` lines 98-306) live in a test script, built on `alongkit.session.SESSION_ENV_VARS` (`session.py` line 322). An interactive child launched from an agent session must not inherit that session's binding.
6. `proc.run_passthrough()` (`proc.py` line 256) already runs a command with inherited stdio and returns its exit code, resolving `.cmd` shims on Windows through `_resolve_cmd()` (line 97).

## Design / Decisions

1. **Command surface (ticket question, default)**: one command, `along inference launch <runtime> [<endpoint>] [--dry-run] [-m|--model <id>] [-b|--binary <path>] [-- <extra args>]`, in the existing `along inference` router; no five top-level `along <harness>` commands and no `along run --interactive` alias (one implementation, one help text). The parent's REQ-4 wording `along <harness> --inference <name>` is read with this syntax.
2. **Shared builder**: `inference.interactive_argv(runtime, launch, *, binary, model_override, extra_args) -> List[str]`; per harness, no headless flags (REQ-3):
   - `claude`: `[claude]` (+ `--model <id>` only with an override); endpoint, model family vars and token come from `Launch.env` / `secret_env` (inference.py lines 378-396). Never `-p`, `--output-format`, `--no-session-persistence`, `--dangerously-skip-permissions`.
   - `codex`: `[codex, -m <model>, *Launch.args]` in the isolated `CODEX_HOME` from Order 18 (config + Along hooks), plus `--dangerously-bypass-hook-trust` if the Order 18 flag probe confirms the interactive CLI accepts it; otherwise refuse (exit 2) rather than start Codex with skipped hooks.
   - `opencode`: `[opencode, -m along-local/<model>]` with `OPENCODE_CONFIG_CONTENT` (line 444).
   - `pi`: `[pi, --provider along-local, --model <model>]` with the temp `PI_CODING_AGENT_DIR` from Order 20.
   - `dsh`: `[dsh, --model <model>]` with the `DEEPSEEK_*` mapping from Order 19; Step 1 confirms the interactive invocation with `dsh --help`.
3. **Child environment**: start from `os.environ` (an interactive TUI needs the user's terminal env, unlike the allow-listed runner env), remove `ROUTING_SCRUB_VARS` (Order 19) and the parent-session / host-agent variables, then apply `Launch.env` and `Launch.secret_env`. The session-variable logic moves from the probe into `inference.scrub_host_agent_env(env) -> Dict[str, str]` (library), and `acp_probe.py` imports it, so there is one list.
4. **Lifecycle (REQ-2)**: `prepare_launch(runtime, endpoint, ensure_endpoint=not dry_run)` (probe + `ensure`, wire-API check -> exit 2, unavailable -> exit 1); binary via `service_config.resolve_runner_binary()` and `preflight_runtime()` as `along run` does (ops.py lines 440-452); runtime home via `runtime_home.temp_runtime_home()` for `codex` / `pi`; `proc.run_passthrough(argv, cwd=os.getcwd(), env=child_env)`; `finally` removes the temp home; Ctrl+C returns 130 after cleanup. Secrets exist only in the child env.
5. **Dry run (REQ-5)**: no `ensure`, no temp dir, no process; prints JSON `{runtime, endpoint, cwd, command, env}` where `env` is `Launch.redacted_env()` plus the scrubbed-variable names, and the output passes through `scrub_literal_secrets()`. The runtime home appears as `<temp, created at launch>` with its file names.

## Steps

### Step 1: Verify interactive flags per harness
- **Files**: none (results recorded in the `interactive_argv` docstring).
- Run `--help` for `claude`, `codex`, `opencode`, `pi`, `dsh` on the maintainer machine: confirm model flags and that each starts a TUI without a prompt argument; confirm whether interactive `codex` accepts `--dangerously-bypass-hook-trust`.

### Step 2: Library pieces (REQ-1, REQ-3, REQ-4)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/runtime_home.py`, `tests/conformance/acp_probe.py`.
- `interactive_argv()` (Decision 2), `scrub_host_agent_env()` (Decision 3, moved from the probe; the probe imports it), and a small `runtime_home.prepare_for(runtime, home, launch, endpoint, repo_root)` dispatcher over the Order 18 / Order 20 helpers.

### Step 3: `along inference launch` (REQ-1, REQ-2, REQ-5)
- **Files**: `scripts/alongkit/commands/inference.py`.
- Parser entries in `build_parser()` and `_subparser_for()`, `_print_help()` line, `_handle_launch()` per Decision 4 / 5, dispatch in `handle_inference_command()`. Exit codes: 0 / child code, 1 unavailable or binary missing, 2 config / unsupported / refused, 130 interrupt.

### Step 4: Hermetic tests (acceptance 4)
- **Files**: `tests/test_inference_launch.py` (new), `tests/test_inference_cli.py`.
- Temp `ALONG_HOME` with a local endpoint fixture; `proc.run_passthrough`, `inference.health` and `inference.ensure` patched; per harness:
  - argv has no headless flag (`-p`, `--output-format`, `exec`, `--json`, `run`, `--format`, `--dangerously-skip-permissions`, `--no-session`);
  - wire-API refusal exits 2 and never calls `run_passthrough`;
  - `--dry-run` never calls `ensure` (patched to raise), creates no temp dir, and masks the secret (`api_key: "${TEST_KEY}"` with a known value that must not appear in stdout);
  - secrets appear in the child env passed to `run_passthrough` and nowhere else; parent-session vars (`ALONG_SESSION_ID`, `CLAUDECODE`) and routing-scrub vars are absent;
  - the Pi / Codex temp home exists during the patched call and is gone afterwards, also when the call raises `KeyboardInterrupt` (exit 130).
- `tests/test_acp_probe_logger.py` (existing probe tests) stays green after the helper move.

### Step 5: Docs and live smoke
- **Files**: `docs/topic--cli-reference.md`, `docs/topic--local-inference.md`.
- Document the command, exit codes, dry run, and per-harness argv; `along inference env` stays for shell workflows. Run `along kb-sync`.
- Live smoke on the maintainer's Windows host with the local endpoint (part of the parent's Step B2): `along inference launch <rt>` for all five harnesses opens the TUI in `cwd` and answers one prompt.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference_launch.py tests/test_inference_cli.py tests/test_inference.py tests/test_acp_probe_logger.py -q`
- `python .along/scripts/test.py -q`.
- Live smoke per Step 5 (manual, interactive).
- `along lint`, `along sanitize`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 one CLI command launches the five harnesses interactively in `cwd` on a configured endpoint (`default` when omitted) | 2, 3, 5 |
| REQ-2 probe + `ensure` before launch, non-zero on wire-API / health failure, secrets only in the child env | 3, 4 |
| REQ-3 no headless flags, stdio attached to the terminal | 1, 2, 4 |
| REQ-4 `dsh` and `pi` custom endpoints without touching user-global harness files | parent Phase A (dsh), Order 20 (pi); consumed in 2 |
| REQ-5 dry run (here and on `along run --inference`) never ensures and masks secrets | 3, 4; `along run` part in parent Phase A |

## Risks & Edge Cases
- **Interactive Codex and hook trust**: if the interactive CLI lacks the bypass flag, Codex launch is refused (exit 2) with the reason; the user can still use `along run codex` (one-shot, Order 18).
- **Temp home lost on hard kill** (terminal closed, `SIGKILL`): the directory stays in the temp dir; it holds no secrets (only config, hooks, `models.json`). The prefix (`along-codex-`, `along-pi-`) makes it attributable; debt--test-temp-dir-leak style cleanup can sweep it.
- **Windows shims**: `run_passthrough()` resolves `.cmd` shims; Codex `-c` values are already written without inner quotes for `cmd.exe` (inference.py lines 403-404).
- **Session binding leaks**: launched from inside an agent session, the child must not report as that session; Decision 3 removes the binding variables, tested in Step 4.

## Open questions for the operator
- **Command naming** (ticket question): `along inference launch <runtime> [<endpoint>]`, no top-level per-harness commands, no `along run --interactive` alias. Default: yes; the ticket stays a child of feat--harness-config-only-routing rather than being merged into it.
