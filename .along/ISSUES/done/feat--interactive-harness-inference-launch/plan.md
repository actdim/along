# Plan: `along inference launch <runtime>` - interactive harness sessions on Along inference endpoints

Execution Mode: Role-Based
Order: 21 (child of feat--harness-config-only-routing; after Order 20, before Order 19 Phase B)
Depends on: feat--harness-config-only-routing Phase A (Order 19: `prepare_launch()`, `ROUTED_RUNTIMES`, `ROUTING_SCRUB_VARS`, `dsh` mapping, dry run without `ensure`), feat--pi-custom-endpoint-support (Order 20: Pi `Launch.home_files`, `runtime_home.prepare_pi_home()`), bug--codex-acp-headless-gaps (Order 18: `runtime_home.temp_runtime_home()`, `prepare_codex_home()`, hook-trust flag probe), debt--test-temp-dir-leak (Order 10: `tests/hermetic.py` `along_home(self)`, `temp_dir(self)`)
Touches: `scripts/alongkit/commands/inference.py`, `scripts/alongkit/inference.py`, `scripts/alongkit/runtime_home.py`, `tests/conformance/acp_probe.py`, `tests/test_inference_launch.py` (new), `tests/test_inference_cli.py`, `docs/topic--cli-reference.md`, `docs/topic--local-inference.md`

## Problem & Root Cause (verified in code, 2026-12-18)

1. **Headless only**: `along run <rt> --inference` (`commands/ops.py` `handle_run_command()` line 201, runner branch lines 297-470) always goes through `BaseRunner.execute_run()` (base.py line 408), which builds headless argv (`claude -p --output-format json`, `codex exec --json ... -`, `opencode run --format json`, `pi -p --mode json --no-session`, `dsh --profile headless --json -`) and parses JSON from captured stdout. There is no stdio passthrough path.
2. **Manual env workflow**: `along inference env` (`commands/inference.py` `_handle_env()`, line 235) only prints shell lines; for Codex the provider flags appear only as a comment `# args: ...` (line 303) that the user must copy.
3. **Harness coverage**: `dsh` and `pi` are handled by the parent's Phase A and by Order 20; this ticket's REQ-4 is satisfied there and only consumed here (ticket text predates that split).
4. **Dry run ensures**: `along run --inference --dry-run` calls `inference.ensure()` (ops.py line 422); fixed in the parent's Phase A (REQ-6 there); this ticket's REQ-5 adds the same guarantee for the new command.
5. **Env hygiene exists only in the probe**: the lists of parent-session and host-agent variables (`_PARENT_SESSION_VARS` line 98, `_HOST_AGENT_VARS`, `_HOST_AGENT_VAR_PREFIXES`, `_PROVIDER_KEY_VARS` line 296, `_is_host_agent_var()` line 299, `_child_env()` line 309, all in `tests/conformance/acp_probe.py`) live in a test script, built on `alongkit.session.SESSION_ENV_VARS` (`session.py` line 322). An interactive child launched from an agent session must not inherit that session's binding.
6. `proc.run_passthrough(cmd, cwd=None, env=None, shell=False) -> int` (`proc.py` line 256) already runs a command with inherited stdio and returns its exit code (127 when the binary cannot start), resolving `.cmd` shims on Windows through `_resolve_cmd()` (line 97). It passes `env` through `child_env(base=env)`, so the caller must hand it the complete environment.
7. The router `handle_inference_command()` (`commands/inference.py` line 315) knows `show`, `ensure`, `env`; parser `build_parser()` line 24, `_print_help()` line 57, `_subparser_for()` line 65.

## Design / Decisions

1. **Command surface**: one command, `along inference launch <runtime> [<endpoint>] [--dry-run] [-m|--model <id>] [-b|--binary <path>] [-- <extra args>]`, in the existing `along inference` router; no five top-level `along <harness>` commands and no `along run --interactive` alias (one implementation, one help text). The parent's REQ-4 wording `along <harness> --inference <name>` is read with this syntax. `<endpoint>` omitted -> `inference.default` (via `prepare_launch(runtime, None, ...)`).
2. **Shared builder**: `inference.interactive_argv(runtime: str, launch: Launch, *, binary: str, model_override: Optional[str] = None, extra_args: Sequence[str] = ()) -> List[str]`; per harness, no headless flags (REQ-3); `extra_args` are appended last:
   - `claude`: `[binary]` (+ `--model <id>` only with an override); endpoint, model family vars and token come from `Launch.env` / `secret_env` (inference.py lines 378-395). Never `-p`, `--output-format`, `--no-session-persistence`, `--dangerously-skip-permissions`.
   - `codex`: `[binary, "-m", <model>, *Launch.args]` in the isolated `CODEX_HOME` from Order 18 (config + Along hooks), plus `--dangerously-bypass-hook-trust` if the Order 18 flag probe confirms the interactive CLI accepts it; otherwise `InferenceUnsupported("interactive codex cannot trust Along hooks in an isolated CODEX_HOME; use along run codex")` -> exit 2, rather than start Codex with skipped hooks.
   - `opencode`: `[binary, "-m", "along-local/<model>"]` with `OPENCODE_CONFIG_CONTENT` (inference.py line 444).
   - `pi`: `[binary, "--provider", "along-local", "--model", <model>]` with the temp `PI_CODING_AGENT_DIR` from Order 20.
   - `dsh`: `[binary, "--model", <model>]` with the `DEEPSEEK_*` mapping from Order 19; Step 1 confirms the interactive invocation with `dsh --help`.
   - Any other runtime -> `InferenceUnsupported`.
3. **Child environment**: `inference.scrub_host_agent_env(env: Mapping[str, str]) -> Dict[str, str]` (library; logic moved verbatim from `acp_probe._is_host_agent_var()` including the `ANTHROPIC_BASE_URL` rule, together with the four constants; `acp_probe.py` imports them from `alongkit.inference` so there is one list). Build order in `_handle_launch()`, fixed: (a) `env = dict(os.environ)`; (b) drop keys in `inference.ROUTING_SCRUB_VARS` (Order 19); (c) `env = scrub_host_agent_env(env)`; (d) set the runtime home var (`CODEX_HOME` or `PI_CODING_AGENT_DIR`) when a temp home exists; (e) `env.update(launch.env)`; (f) `env.update(launch.secret_env)`. An interactive TUI needs the user's terminal env, unlike the allow-listed runner env. If importing `alongkit.session` from `inference.py` creates an import cycle, import `SESSION_ENV_VARS` inside the function.
4. **Lifecycle (REQ-2)**: `prepare_launch(runtime, endpoint, ensure_endpoint=not dry_run)` (probe + `ensure`, wire-API check -> exit 2, unavailable -> exit 1); binary via `service_config.resolve_runner_binary(runtime, binary_override=binary)` (line 648) and `service_config.preflight_runtime()` (line 677) as `along run` does (ops.py lines 440-452); runtime home via `runtime_home.temp_runtime_home("along-codex-" | "along-pi-")` + `runtime_home.prepare_for()` for `codex` / `pi`; `proc.run_passthrough(argv, cwd=os.getcwd(), env=child_env)`; `finally` removes the temp home; `KeyboardInterrupt` returns 130 after cleanup. Secrets exist only in the child env.
5. **Dry run (REQ-5)**: no `ensure`, no temp dir, no process; prints JSON `{"runtime", "endpoint", "cwd", "command", "env", "scrubbed", "runtime_home"}` where `env` is `Launch.redacted_env()`, `scrubbed` is the sorted list of removed variable names (names only), `runtime_home` is `"<temp, created at launch>"` with `home_files` names or `null`; the whole output passes through `scrub_literal_secrets(out, launch.secret_values())`.

## Steps

Each step is one commit (`/along-commit`, refs this issue).

### Step 1: Verify interactive flags per harness
- **Files**: none (results recorded in the `interactive_argv` docstring in Step 2).
- Run `--help` for `claude`, `codex`, `opencode`, `pi`, `dsh` on the maintainer machine: confirm the model flag of each and that each starts a TUI without a prompt argument; confirm whether interactive `codex` accepts `--dangerously-bypass-hook-trust` (compare with the Order 18 probe result).
- **Done check**: five lines of facts ready for the docstring.

### Step 2: Library pieces (REQ-1, REQ-3, REQ-4)
- **Files**: `scripts/alongkit/inference.py`, `scripts/alongkit/runtime_home.py`, `tests/conformance/acp_probe.py`, `tests/test_inference_launch.py` (new).
- `inference.py`: `interactive_argv()` (Decision 2), `scrub_host_agent_env()` plus the moved constants `PARENT_SESSION_VARS`, `HOST_AGENT_VARS`, `HOST_AGENT_VAR_PREFIXES`, `PROVIDER_KEY_VARS` (public names, add to `__all__`).
- `runtime_home.py`: `prepare_for(runtime: str, home: str, launch: Launch, endpoint: Endpoint, *, repo_root: Optional[str]) -> None` -> `prepare_codex_home(home, endpoint, launch, repo_root=repo_root)` for `codex`, `prepare_pi_home(home, launch, repo_root=repo_root)` for `pi`, `ValueError` otherwise; `needs_home(runtime: str) -> bool` (`codex`, `pi`).
- `acp_probe.py`: delete the local constants and `_is_host_agent_var()`; `_child_env()` (line 309) becomes `env = along_inference.scrub_host_agent_env(os.environ); env.update(extra or {})`.
- Tests (`tests/test_inference_launch.py`, class `TestInteractiveArgv`): `test_argv_<rt>_has_no_headless_flags` for each of the five runtimes (assert none of `-p`, `--print`, `--output-format`, `exec`, `--json`, `run`, `--format`, `--dangerously-skip-permissions`, `--no-session`, `--mode` in argv, and the model flag present); `test_argv_appends_extra_args_last`; `test_argv_unknown_runtime_unsupported`. Class `TestScrubHostAgentEnv`: `test_removes_session_vars` (`ALONG_SESSION_ID`, `CLAUDECODE` gone), `test_keeps_terminal_vars` (`PATH`, `TERM` kept), `test_anthropic_base_url_rule` (dropped without a provider key var, kept with one).
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference_launch.py tests/test_acp_probe_logger.py tests/test_runtime_home.py -q` green.

### Step 3: `along inference launch` (REQ-1, REQ-2, REQ-5)
- **Files**: `scripts/alongkit/commands/inference.py`, `tests/test_inference_launch.py`, `tests/test_inference_cli.py`.
- `build_parser()` (line 24): `p_launch = sub.add_parser("launch", ...)` with `runtime` (positional), `name` (`nargs="?"`), `--dry-run`, `-m/--model`, `-b/--binary`; `extra` collected after `--` (split `args` at the first `--` before argparse). `_subparser_for()` (line 65) returns it for `"launch"`; `_print_help()` (line 57) adds `launch <runtime> [<endpoint>]  Start a harness interactively on an endpoint`; `handle_inference_command()` (line 315) dispatches `launch` to `_handle_launch(rest)` and the unknown-subcommand message lists `launch`.
- `_handle_launch(args: List[str]) -> int` per Decisions 3-5. Exit codes: child code (0 on success), 1 unavailable endpoint or binary missing (`RuntimeNotConfiguredError`, or 127 from `run_passthrough`), 2 config / unsupported / refused / bad arguments, 130 interrupt. Errors print `[Error] <exc>` to stderr as the other handlers do.
- Tests (`tests/test_inference_launch.py`, class `TestLaunchCommand`; fixture: `hermetic.along_home(self)` with `config.yaml` holding endpoint `ep-a` (`base_url: http://127.0.0.1:9`, all three APIs, `api_key: "${TEST_KEY}"`) as `inference.default`, `.env` with `TEST_KEY=sk-launch-secret-9`; cwd a `hermetic.temp_dir(self)`; `proc.run_passthrough`, `inference.health`, `inference.ensure`, `service_config.preflight_runtime` and `resolve_runner_binary` patched):
  - `test_launch_<rt>_passes_secret_only_in_child_env` for the five runtimes: `run_passthrough` called once with `cwd == os.getcwd()`; the secret appears in its `env`; captured stdout / stderr do not contain it.
  - `test_launch_scrubs_session_and_login_vars`: with `ALONG_SESSION_ID`, `CLAUDECODE`, `OPENAI_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` in `os.environ` (patched), none reach the child env except values `Launch` sets.
  - `test_launch_wire_api_refusal_exit_2`: endpoint with only `anthropic-messages`, runtime `opencode` -> 2, `run_passthrough` not called.
  - `test_launch_unavailable_exit_1`: `ensure` raises `InferenceUnavailable` -> 1.
  - `test_launch_no_endpoint_exit_2`: config without `inference.default`, no name -> 2.
  - `test_launch_dry_run_never_ensures`: `ensure` patched with `side_effect=AssertionError`, `tempfile.mkdtemp` patched to fail, `run_passthrough` not called; stdout JSON has `command`, `env` with `<redacted>`, and no `sk-launch-secret-9`.
  - `test_launch_temp_home_removed` (codex and pi): the home dir exists while the patched `run_passthrough` runs and is gone afterwards; `test_launch_temp_home_removed_on_interrupt`: `run_passthrough` raises `KeyboardInterrupt` -> exit 130, dir gone.
  - `test_launch_returns_child_exit_code`: `run_passthrough` returns 7 -> 7.
- `tests/test_inference_cli.py`: `test_help_lists_launch`.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference_launch.py tests/test_inference_cli.py tests/test_inference.py tests/test_acp_probe_logger.py -q` green.

### Step 4: Docs and live smoke
- **Files**: `docs/topic--cli-reference.md`, `docs/topic--local-inference.md`.
- Document the command, exit codes, dry run, and per-harness argv; `along inference env` stays for shell workflows. Run `along kb-sync`. (Order 19 Phase B adds the shared routing rule block around this text.)
- Live smoke on the maintainer's Windows host with the local endpoint (part of the parent's Step B2): `along inference launch <rt>` for all five harnesses opens the TUI in `cwd` and answers one prompt.
- **Done check**: `python scripts/along_kb_sync.py --check` clean; live smoke recorded (or pending with reason).

## Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference_launch.py tests/test_inference_cli.py tests/test_inference.py tests/test_acp_probe_logger.py tests/test_runtime_home.py -q` - expected: all pass.
2. `python .along/scripts/test.py -q` - expected: green (pre-existing failures filed, not fixed here).
3. `along lint scripts/alongkit tests docs/topic--cli-reference.md docs/topic--local-inference.md .along/ISSUES/feat--interactive-harness-inference-launch` - expected: no findings.
4. `along sanitize` - expected: clean.
5. Live smoke per Step 4 (manual, interactive).

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference_launch.py tests/test_inference_cli.py tests/test_inference.py tests/test_acp_probe_logger.py tests/test_runtime_home.py -q`
- `python .along/scripts/test.py -q`.
- Live smoke per Step 4 (manual, interactive).
- `along lint`, `along sanitize`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 one CLI command launches the five harnesses interactively in `cwd` on a configured endpoint (`default` when omitted) | 2, 3, 4 |
| REQ-2 probe + `ensure` before launch, non-zero on wire-API / health failure, secrets only in the child env | 3 |
| REQ-3 no headless flags, stdio attached to the terminal | 1, 2, 3 |
| REQ-4 `dsh` and `pi` custom endpoints without touching user-global harness files | parent Phase A (dsh), Order 20 (pi); consumed in 2 |
| REQ-5 dry run (here and on `along run --inference`) never ensures and masks secrets | 3; `along run` part in parent Phase A |

## Definition of done
- [x] AC1: `along inference launch` works for claude, codex, opencode, dsh, pi with stdio passthrough (`TestLaunchCommand` per-runtime tests green; live smoke in Step 4 / parent B2).
- [x] AC2: `along inference env` and `along run --inference` support `dsh` and `pi` (delivered by Order 19 Phase A and Order 20; verify both are closed before closing this issue).
- [x] AC3: `--dry-run` prints redacted command / env without `ensure` (`test_launch_dry_run_never_ensures`).
- [x] AC4: hermetic tests for argv, wire-API refusal, temp home cleanup (incl. interrupt), secret redaction, dry run green.
- [x] AC5: `docs/topic--local-inference.md` and `docs/topic--cli-reference.md` updated; `python .along/scripts/test.py -q` green; `along lint` / `along sanitize` clean.

## Risks & Edge Cases
- **Interactive Codex and hook trust**: if the interactive CLI lacks the bypass flag, Codex launch is refused (exit 2) with the reason; the user can still use `along run codex` (one-shot, Order 18).
- **Temp home lost on hard kill** (terminal closed, `SIGKILL`): the directory stays in the temp dir; it holds no secrets (only config, hooks, `models.json`). The prefix (`along-codex-`, `along-pi-`) makes it attributable; debt--test-temp-dir-leak style cleanup can sweep it.
- **Windows shims**: `run_passthrough()` resolves `.cmd` shims; Codex `-c` values are already written without inner quotes for `cmd.exe` (inference.py lines 403-404).
- **Session binding leaks**: launched from inside an agent session, the child must not report as that session; Decision 3 removes the binding variables, tested in Step 3.

## Decisions taken
- **Command naming** (ticket question): `along inference launch <runtime> [<endpoint>]`, no top-level per-harness commands, no `along run --interactive` alias; the ticket stays a child of feat--harness-config-only-routing rather than being merged into it. (default, operator may override)
- **Codex without the hook-trust flag**: refuse (exit 2), never start with skipped hooks. (default, operator may override)
- Operator rules (2026-12-18): endpoint selection is `<endpoint>` argument -> `inference.default` -> exit 2; names are free-form; the runtime is always the explicit `<runtime>` argument (no built-in default runtime for this command); the routing rule covers this command because Along starts the process.

## Do not
- Do not change `prepare_launch()`, `runtime_launch()` branches, `ROUTING_SCRUB_VARS` or `BaseRunner.build_env()` (Order 19), nor `prepare_codex_home()` / `prepare_pi_home()` (Orders 18 / 20); only call them.
- Do not add top-level `along claude|codex|...` commands or an `along run --interactive` flag.
- Do not write to `~/.claude`, `~/.codex`, `~/.pi/agent` or the real `~/.along` in code or tests.
- Do not print secret values anywhere but the child env (no logs, no dry-run output).
- Do not keep a second copy of the session / host-agent variable lists in `acp_probe.py`.
- Do not hand-edit projections; do not edit existing tests to make them pass (the probe tests must stay green unchanged).

## Revision 2 (2026-12-20T17:13:38Z, along plan revise)

Reason: Step 1 verified opencode v2.4.2 rejects -m/--model and dsh 0.2.2-rc.5 requires --profile web without --model

Adjusted interactive argv based on verified Step 1 CLI `--help` / flag-check output on this Windows host (2026-12-20):

- `opencode v2.4.2`: top-level `opencode` rejects both `-m` and `--model` (`Unrecognized flag`). Use `[binary, "--standalone"]` so OpenCode starts a private server reading `OPENCODE_CONFIG_CONTENT` (`model: along-local/<model>`). If `--model <override>` is supplied to `along inference launch opencode`, `_handle_launch` updates the inline `OPENCODE_CONFIG_CONTENT` JSON copy in child env (never modifying `runtime_launch()`).
- `dsh 0.2.2-rc.5`: requires `--profile <name>`, rejects `--model` on both `headless` and `web`, has no `tui` profile, and marks `desktop` Electron-only. Use `[binary, "--profile", "web"]` (the only shipped terminal-launched interactive profile) with `DEEPSEEK_*` env vars. If `--model <override>` is supplied to `along inference launch dsh`, `_handle_launch` sets `DEEPSEEK_MODEL` in child env.
- `codex 0.178.0`: verified `--dangerously-bypass-hook-trust` is present on top-level `codex --help` as well as `codex exec --help`. Probe `[binary, "--help"]` via cached `inference.supports_codex_interactive_hook_trust(binary)` and fail closed with `InferenceUnsupported` (exit 2) when absent.
- `claude 2.1.346` and `pi 1.8.0`: unchanged (`[binary]` + optional `--model`, and `[binary, "--provider", "along-local", "--model", <model>]`).
- Step 2 test updates: `test_argv_<rt>_has_no_headless_flags` asserts the verified interactive argv for each runtime (including `opencode` `--standalone` without invalid `-m` and `dsh` `--profile web` without invalid `--model`).
- Step 3 CLI tracking note: `along team step-done` does not exist in `along team --help`; step transitions use `along scratch update <slug> --step <N> --step-status <status>`.
