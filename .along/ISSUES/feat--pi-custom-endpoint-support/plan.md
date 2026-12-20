# Plan: Pi on Along inference endpoints via a run-scoped `PI_CODING_AGENT_DIR`

Execution Mode: Role-Based
Order: 20 (child of feat--harness-config-only-routing; after its Phase A, before Order 21)
Depends on: feat--harness-config-only-routing Phase A (Order 19: `prepare_launch()`, `ROUTED_RUNTIMES`, `ROUTING_SCRUB_VARS`, `BaseRunner._runtime_home_env`), bug--codex-acp-headless-gaps (Order 18: `scripts/alongkit/runtime_home.py` with `temp_runtime_home()` and the runner-owned temp home pattern), debt--compose-style-env-references (Order 7: `api_key: "${NAME}"` and `resolve_endpoint_key()`), debt--test-temp-dir-leak (Order 10: `tests/hermetic.py` `along_home(self)`, `temp_dir(self)`)
Touches: `scripts/alongkit/inference.py`, `scripts/alongkit/runtime_home.py`, `scripts/alongkit/runner/pi.py`, `scripts/alongkit/commands/inference.py`, `tests/test_runtime_home.py`, `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_runtime_adapters.py`, `tests/test_harness_routing.py`, `docs/topic--local-inference.md`

## Problem & Root Cause (verified in code, 2026-12-18)

- `inference.runtime_launch()` (inference.py line 345) refuses Pi outright: `if rt == "pi": raise InferenceUnsupported(...)` (lines 353-357); `RUNTIME_API_MAP` (line 47) has no `pi`, so `along inference env --runtime pi` exits 2 (`commands/inference.py` `_handle_env()`, line 235, check at line 241) and so does `along run pi --inference` (`commands/ops.py` line 413). After Order 19 Phase A, `along run pi` without `--inference` also exits 2 (routing is mandatory), so this ticket is what makes Pi usable again.
- Installed `pi` 1.8.0 ignores `OPENAI_BASE_URL` (measured in feat--host-local-inference-endpoint); Pi takes custom providers from `models.json` in its agent dir, which `PI_CODING_AGENT_DIR` relocates. `PiRunner` (`runner/pi.py` line 82) already passes `PI_CODING_AGENT_DIR` and the `PI_` prefix through (`RUNTIME_ENV_ALLOW` lines 91-99, prefix line 100) and `build_command()` (line 110) builds `pi -p --mode json --no-session [--model M] [--thinking E]`. `PiRunner` has no `execute_run()` override; `BaseRunner.execute_run()` is at base.py line 408.
- Relocating the agent dir also hides the user's global Pi extensions, including Along's gate extension, which `hooks/config.py` `install_pi_hooks()` (line 1842) writes to `<agent dir>/extensions/along-gates.ts`. A routed run without that file would fail open. `install_pi_hooks(is_global=True, target_home=<dir>)` writes it into any directory (line 1850 uses `target_home` first).
- The ticket's REQ-2 names `api_key_env`; after Order 7 the key is `api_key: "${NAME}"` (ticket text is stale on this point, as its own coordination note says).

## Design / Decisions

1. **Wire API**: `RUNTIME_API_MAP["pi"] = "openai-chat"`; Pi's provider `api` value for it is `"openai-completions"` (Pi's name for Chat Completions). Endpoints without `openai-chat` are refused with `InferenceUnsupported`.
2. **Generated `models.json`** (no secrets, ever):
   ```json
   {"providers": {"along-local": {"baseUrl": "<base_url>/v1", "api": "openai-completions",
     "apiKey": "<KEY_VAR_NAME>",
     "models": [{"id": "<model>", "name": "along: <profile or model>", "contextWindow": <context>,
                 "maxTokens": <context // 4>, "reasoning": true}]}}}
   ```
   `apiKey` holds the variable name from Order-7 `resolve_endpoint_key()` (single `${NAME}` -> `NAME`, composite -> `ALONG_INFERENCE_KEY_<ENDPOINT>`, none -> `ALONG_LOCAL_INFERENCE_KEY` with the `local-no-key` placeholder), and the value goes only into `Launch.secret_env` (keyless: `Launch.env`). Step 1 first confirms against the installed Pi's `docs/models.md` that `apiKey` resolves an environment variable name; if it does not, Pi is refused for endpoints with a secret key (`InferenceUnsupported("Pi models.json cannot reference an environment variable for apiKey; endpoint '<name>' has a secret key")`; keyless local endpoints still work) rather than writing a secret into a file (REQ-2).
3. **`Launch` carries files, the runner owns the directory**: `Launch` (inference.py line 88) gains `home_files: Dict[str, str] = field(default_factory=dict)` (file name -> content, never secrets) and `home_env: str = ""` (`"PI_CODING_AGENT_DIR"` for Pi, empty otherwise). `runtime_launch("pi")` fills `home_files={"models.json": ...}`, `home_env="PI_CODING_AGENT_DIR"`, `args=("--provider", "along-local")`, `model=<model>`. `runtime_home.prepare_pi_home(home: str, launch: Launch, *, repo_root: Optional[str]) -> None` writes each `home_files` entry (UTF-8, `\n`) and calls `install_pi_hooks(repo_root=repo_root, is_global=True, target_home=home)`; when the returned status is not `installed` / `present` it raises `RuntimeError("Pi gate extension could not be installed into the run home: <detail>")` (fail closed). `PiRunner.execute_run()` (new override, same signature as `BaseRunner.execute_run()`) does, only when `self.inference` has `home_files` and the run is not a dry run: `with runtime_home.temp_runtime_home("along-pi-") as home: prepare_pi_home(...); self._runtime_home_env = {"PI_CODING_AGENT_DIR": home}; return super().execute_run(...)`, and resets `self._runtime_home_env = {}` in `finally`. The directory is removed after the run, also on errors (REQ-1). The user's `~/.pi/agent/` (including `auth.json` logins and `models.json`) is never read or written. `_runtime_home_env` is the Order 19 Phase A attribute applied after the login scrub (see Order 19 "Conflict with Order 18"); if Order 19 lands without it, set `env_overrides["PI_CODING_AGENT_DIR"]` instead (the var is not in `ROUTING_SCRUB_VARS`).
4. **`along inference env --runtime pi`**: a shell snippet needs a directory that outlives the command, so `env` writes the same files to a stable host path `<ALONG_HOME>/inference/pi/<endpoint>/` (regenerated on every call, no secrets inside, never in a repository; `ALONG_HOME` resolved with `service_config.resolve_global_dir()`, line 193) and prints `PI_CODING_AGENT_DIR=<that path>` plus `# args: --provider along-local --model <model>`. It also installs the gate extension there via `prepare_pi_home()`. Runs (`along run pi`, pipelines, and the Order 21 launcher) always use the temp directory.
5. **Dry run** prints `home_files` names and the redacted `models.json` content and `PI_CODING_AGENT_DIR=<temp, created at run>`; it creates nothing on disk and never ensures (Order 19 REQ-6).

## Steps

Each step is one commit (`/along-commit`, refs this issue).

### Step 1: Confirm Pi's provider schema (REQ-1, REQ-2)
- **Files**: none (read-only check; results recorded in the `runtime_home.prepare_pi_home()` docstring in Step 3).
- Read the installed Pi package docs (`models.md`, `llama-cpp.md` under `npm root -g`/`@earendil-works/pi-coding-agent/docs/`) and run `pi --help` once. Record: the `providers.<id>` keys, the `api` value for Chat Completions, whether `apiKey` takes an env var name, the `--provider` / `--model` flags, and `pi --version`. If field names differ from Decision 2, use the documented names; never guess.
- **Done check**: the five facts are written down in the step's commit message body or the plan's session log.

### Step 2: `runtime_launch("pi")` and `Launch.home_files` (REQ-1, REQ-2)
- **Files**: `scripts/alongkit/inference.py`, `tests/test_inference.py`.
- Delete the Pi refusal (lines 353-357); add `RUNTIME_API_MAP["pi"] = "openai-chat"`; add the `elif rt == "pi":` branch after the `dsh` branch (Order 19 A3) building `models.json` (Decision 2) with `json.dumps(obj, indent=2, sort_keys=True)`; add `home_files` / `home_env` to `Launch` (defaults keep every other runtime unchanged); `Launch.__repr__` (line 99) adds `home_files=<sorted file names>` only, never contents.
- Tests (`tests/test_inference.py`, class `TestPiLaunch`):
  - `test_pi_models_json_keyless`: endpoint without `api_key` -> `json.loads(launch.home_files["models.json"])["providers"]["along-local"]["apiKey"] == "ALONG_LOCAL_INFERENCE_KEY"`, `launch.env["ALONG_LOCAL_INFERENCE_KEY"] == "local-no-key"`, `baseUrl` ends with `/v1`, `launch.args == ("--provider", "along-local")`, `launch.home_env == "PI_CODING_AGENT_DIR"`.
  - `test_pi_models_json_secret_key_not_written`: endpoint `api_key: "${PI_TEST_KEY}"`, env_map `{"PI_TEST_KEY": "sk-pi-secret-1"}` -> `"sk-pi-secret-1"` not in `home_files["models.json"]`, not in `repr(launch)`; `launch.secret_env["PI_TEST_KEY"] == "sk-pi-secret-1"`; `apiKey == "PI_TEST_KEY"`.
  - `test_pi_refuses_without_openai_chat`: `apis: ["anthropic-messages"]` -> `InferenceUnsupported`.
  - `test_other_runtimes_have_no_home_files`: claude / codex / opencode launches have `home_files == {}` and `home_env == ""`.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference.py -q` green.

### Step 3: Run-scoped home in `PiRunner` (REQ-1)
- **Files**: `scripts/alongkit/runtime_home.py`, `scripts/alongkit/runner/pi.py`, `tests/test_runtime_home.py`, `tests/test_runtime_adapters.py`, `tests/test_harness_routing.py`.
- `runtime_home.prepare_pi_home()` per Decision 3 (docstring holds the Step 1 facts). `PiRunner.execute_run()` override per Decision 3. `PiRunner.build_command()` (line 110): when `self.inference` is set, merge `Launch.args` (`--provider along-local`) via `merge_args(cmd, list(self.inference.args), self.VALUE_FLAGS)` and use `--model <launch.model>` unless `self.model` overrides. `PiRunner.cli_version` (line 88): set to the version recorded in Step 1.
- Tests (temp `ALONG_HOME` via `hermetic.along_home(self)`, temp repo via `hermetic.temp_dir(self)`, `HOME` / `USERPROFILE` patched to a temp dir, a fake installed `along_hook.py` as `tests/test_hooks_pi.py` does, child process mocked by patching `proc` spawn used by `BaseRunner.execute_run()`):
  - `tests/test_runtime_home.py` `test_prepare_pi_home_writes_models_and_extension`: `models.json` and `extensions/along-gates.ts` exist in the home.
  - `test_prepare_pi_home_fails_closed`: `install_pi_hooks` patched to return `("failed", "x")` -> `RuntimeError`.
  - `tests/test_runtime_adapters.py` `test_pi_run_uses_temp_agent_dir`: during the mocked spawn, the env passed has `PI_CODING_AGENT_DIR` pointing at a dir holding both files; argv contains `--provider along-local` and `--model <model>`.
  - `test_pi_temp_home_removed_after_run` and `test_pi_temp_home_removed_on_error` (mocked spawn raises `RuntimeError`): the dir no longer exists.
  - `test_pi_global_models_json_untouched`: sentinel `<fake HOME>/.pi/agent/models.json` is byte-identical before and after.
  - `test_pi_dry_run_creates_no_dir`: `tempfile.mkdtemp` patched with `side_effect=AssertionError`; dry-run payload lists `models.json` and `PI_CODING_AGENT_DIR=<temp, created at run>`.
  - `tests/test_harness_routing.py` `test_scrub_pi`: host `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` absent from the routed Pi env.
  - Flip the Order 19 interim assertion in `tests/test_runtime_adapters.py` `test_cli_run_reachability_for_all_runner_map_keys`: `pi` now exits 0 in dry run.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_home.py tests/test_runtime_adapters.py tests/test_harness_routing.py tests/test_hooks_pi.py -q` green.

### Step 4: `along inference env --runtime pi` (acceptance 1)
- **Files**: `scripts/alongkit/commands/inference.py`, `tests/test_inference_cli.py`.
- In `_handle_env()` (line 235), after `prepare_launch()`: if `launch.home_files`, compute `<ALONG_HOME>/inference/pi/<endpoint>/`, call `runtime_home.prepare_pi_home(dir, launch, repo_root=None)`, and add `PI_CODING_AGENT_DIR` to the output for `--format json|sh|ps1` (json: `"home_dir": "<path>"` plus `env["PI_CODING_AGENT_DIR"]`). Output scrubbed with `scrub_literal_secrets` as today (line 278).
- Tests (`tests/test_inference_cli.py`): `test_env_pi_writes_stable_home_without_secret` (temp `ALONG_HOME`, secret endpoint key; the printed dir is under `ALONG_HOME`, its `models.json` does not contain the key value, stdout does not contain it); `test_env_pi_sh_format_exports_agent_dir`.
- **Done check**: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference_cli.py -q` green.

### Step 5: Docs and live check
- **Files**: `docs/topic--local-inference.md`.
- Replace the Pi note at line 88 and take `pi` out of the refusal row at line 86; add a Pi row (wire API `openai-chat`, `models.json` in a run-scoped `PI_CODING_AGENT_DIR`, `--provider along-local --model <model>`, gate extension copied into the run home, `along inference env` stable dir). Run `along kb-sync`. (Order 19 Phase B later rewrites this table as a whole; keep the Pi row content so it can be reused.)
- Live (opt-in, `ALONG_LIVE_INFERENCE=1`, test home from Order 16): `along run pi --adhoc -p "Reply with OK"` reaches the local llama.cpp endpoint (server log shows the request) with no OpenAI credentials in the environment.
- **Done check**: `python scripts/along_kb_sync.py --check` clean; live run exits 0 (or recorded as pending if no local server).

## Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_home.py tests/test_inference.py tests/test_inference_cli.py tests/test_runtime_adapters.py tests/test_harness_routing.py tests/test_hooks_pi.py -q` - expected: all pass.
2. `python .along/scripts/test.py -q` - expected: green (pre-existing failures filed, not fixed here).
3. `along lint scripts/alongkit tests docs/topic--local-inference.md .along/ISSUES/feat--pi-custom-endpoint-support` - expected: no findings.
4. `along sanitize` - expected: clean.
5. Opt-in live per Step 5.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_home.py tests/test_inference.py tests/test_inference_cli.py tests/test_runtime_adapters.py tests/test_harness_routing.py tests/test_hooks_pi.py -q`
- `python .along/scripts/test.py -q`.
- Opt-in live per Step 5.
- `along lint`, `along sanitize`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 Pi configured through its custom provider mechanism in a run-scoped `PI_CODING_AGENT_DIR`, global `~/.pi/agent/models.json` untouched | 1, 2, 3, 4 |
| REQ-2 key values redacted in `Launch`, dry run, transcripts and temp files (`api_key: "${NAME}"` after Order 7) | 1, 2, 3, 4 |

## Definition of done
- [x] AC1: `along inference env --runtime pi` (Step 4) and `along run pi` (with or without `--inference`, Step 3) target the configured endpoint; tests `test_env_pi_*`, `test_pi_run_uses_temp_agent_dir` green.
- [x] AC2: hermetic tests for generated provider config and secret redaction green (`TestPiLaunch`, `test_pi_*` in `test_runtime_adapters.py`, `test_prepare_pi_home_*`).
- [x] AC3: Live `pi` invocation verified 2026-12-20 via `python scripts/along_exec.py run pi --adhoc -p "Reply with OK"` against host `qwen35-9b` at `http://127.0.0.1:8080` (exit `0`, `outcome: "done"`, `text: "OK"`, `input_tokens: 6165`, `output_tokens: 2`, `run_id: acee7bcfd2484a419b16c891dad9c41a`), dry-run verified `--provider along-local --model local`, temp `PI_CODING_AGENT_DIR`, `ALONG_LOCAL_INFERENCE_KEY`, and no OpenAI credentials; `inference ensure` + `ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_inference_integration.py -v` in the same session passed `7/7` (`0` skipped).
- [x] `~/.pi/agent/` never written (sentinel test), temp home removed on success and error.
- [x] `along lint`, `along sanitize` clean; full suite executed via `along wrap`.

## Risks & Edge Cases
- **Pi ignores `apiKey` as a variable name**: handled by refusal for keyed endpoints (Decision 2), never by writing the secret.
- **Hooks missing in the run home** would make Pi runs fail open; `prepare_pi_home()` raises when `install_pi_hooks()` does not return `installed` / `present`.
- **Persistent `env` directory** (Decision 4) holds only non-secret files; it is under `ALONG_HOME`, which hermetic tests already redirect.
- **Pi's `models.json` schema changes** between versions: Step 1 pins the observed version in `PiRunner.cli_version` (currently `"0.55.0"` in `runner/pi.py` line 88, while the ticket measured 1.8.0; update it).

## Decisions taken
- **Standalone vs merged** (ticket question): standalone child of feat--harness-config-only-routing, implemented after its Phase A. (default, operator may override)
- **`along inference env --runtime pi` directory**: stable non-secret dir `<ALONG_HOME>/inference/pi/<endpoint>/`. (default, operator may override; alternative: refuse `env` for Pi and point to `along inference launch pi`)
- **Run-home env var**: `PI_CODING_AGENT_DIR` set through `BaseRunner._runtime_home_env` (Order 19 Phase A), matching how Codex sets `CODEX_HOME`. (default, operator may override)
- Operator rules (2026-12-18): endpoint selection is `--inference <name>` / stage `inference:` -> `inference.default` -> exit 2; endpoint names are free-form; routing applies only to Pi processes Along starts (a Pi the user opens under their own login is untouched).

## Do not
- Do not read or write `~/.pi/agent/` (no `models.json`, `auth.json`, extensions) in code or tests.
- Do not write any secret value into `models.json`, the stable `env` dir, logs or run records.
- Do not change `prepare_launch()`, `ROUTING_SCRUB_VARS`, the `dsh` branch or the scrub logic (Order 19), or Codex helpers in `runtime_home.py` (Order 18).
- Do not add `along inference launch` (Order 21).
- Do not use `api_key_env` or `${env:VAR}`; use `api_key: "${NAME}"` via `resolve_endpoint_key()`.
- Do not touch the real `~/.along`; use `hermetic.along_home(self)`.
- Do not hand-edit projections; do not edit tests to make them pass beyond the Order 19 interim `pi` assertion named in Step 3.
