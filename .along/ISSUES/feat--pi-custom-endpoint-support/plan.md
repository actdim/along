# Plan: Pi on Along inference endpoints via a run-scoped `PI_CODING_AGENT_DIR`

Execution Mode: Role-Based
Order: 20 (child of feat--harness-config-only-routing)
Depends on: feat--harness-config-only-routing Phase A (Order 19: `prepare_launch()`, `ROUTED_RUNTIMES`, host-var scrub), bug--codex-acp-headless-gaps (Order 18: `scripts/alongkit/runtime_home.py` and the runner-owned temp home pattern), debt--compose-style-env-references (Order 7: `api_key: "${NAME}"` and `resolve_endpoint_key()`)
Touches: `scripts/alongkit/inference.py`, `scripts/alongkit/runtime_home.py`, `scripts/alongkit/runner/pi.py`, `scripts/alongkit/commands/inference.py`, `tests/test_runtime_home.py`, `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_runtime_adapters.py`, `docs/topic--local-inference.md`

## Problem & Root Cause (verified in code)

- `inference.runtime_launch()` refuses Pi outright: `if rt == "pi": raise InferenceUnsupported(...)` (inference.py line 354); `RUNTIME_API_MAP` (line 47) has no `pi`, so `along inference env --runtime pi` exits 2 (`commands/inference.py` `_handle_env()`, line 241) and so does `along run pi --inference` (`commands/ops.py` line 413).
- Installed `pi` 1.8.0 ignores `OPENAI_BASE_URL` (measured in feat--host-local-inference-endpoint); Pi takes custom providers from `models.json` in its agent dir, which `PI_CODING_AGENT_DIR` relocates. `PiRunner` already passes `PI_CODING_AGENT_DIR` and the `PI_` prefix through (`runner/pi.py` lines 91-100) and builds `pi -p --mode json --no-session [--model M]` (line 110).
- Relocating the agent dir also hides the user's global Pi extensions, including Along's gate extension, which `hooks/config.py` `install_pi_hooks()` (line 1842) writes to `<agent dir>/extensions/along-gates.ts`. A routed run without that file would fail open. `install_pi_hooks(is_global=True, target_home=<dir>)` can write it into any directory.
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
   `apiKey` holds the variable name from Order-7 `resolve_endpoint_key()` (single `${NAME}` -> `NAME`, composite -> `ALONG_INFERENCE_KEY_<ENDPOINT>`, none -> `ALONG_LOCAL_INFERENCE_KEY` with the `local-no-key` placeholder), and the value goes only into `Launch.secret_env`. Step 1 first confirms against the installed Pi's `docs/models.md` that `apiKey` resolves an environment variable name; if it does not, Pi is refused for endpoints with a secret key (keyless local endpoints still work) rather than writing a secret into a file (REQ-2).
3. **`Launch` carries files, the runner owns the directory**: `Launch` gains `home_files: Dict[str, str]` (file name -> content, never secrets) and `home_env: str` (`"PI_CODING_AGENT_DIR"` for Pi, empty otherwise). `runtime_launch("pi")` fills `home_files={"models.json": ...}`, `args=("--provider", "along-local")`, `model=<model>`. `runtime_home.prepare_pi_home(home, launch, *, repo_root)` writes the files and calls `install_pi_hooks(is_global=True, target_home=home)`, failing closed if the hook install fails. `PiRunner.execute_run()` wraps the parent call in `runtime_home.temp_runtime_home("along-pi-")`, sets `env_overrides["PI_CODING_AGENT_DIR"]`, and the directory is removed after the run, also on errors (REQ-1). The user's `~/.pi/agent/` (including `auth.json` logins and `models.json`) is never read or written.
4. **`along inference env --runtime pi` (Q default)**: a shell snippet needs a directory that outlives the command, so `env` writes the same files to a stable host path `<ALONG_HOME>/inference/pi/<endpoint>/` (regenerated on every call, no secrets inside, never in a repository) and prints `PI_CODING_AGENT_DIR=<that path>` plus `# args: --provider along-local --model <model>`. Runs (`along run pi`, pipelines, and the Order 21 launcher) always use the temp directory.
5. **Dry run** prints `home_files` names and the redacted `models.json` content and `PI_CODING_AGENT_DIR=<temp, created at run>`; it creates nothing on disk and never ensures (Order 19 REQ-6).

## Steps

### Step 1: Confirm Pi's provider schema (REQ-1, REQ-2)
- **Files**: none (read-only check recorded in the `runtime_home` docstring).
- Read the installed Pi package docs (`models.md`, `llama-cpp.md` under the global npm root) and run `pi --help` once: confirm the `providers.<id>` keys, the `api` value for Chat Completions, whether `apiKey` takes an env var name, and the `--provider` / `--model` flags. Adjust Decision 2 field names if they differ; never guess.

### Step 2: `runtime_launch("pi")` and `Launch.home_files` (REQ-1, REQ-2)
- **Files**: `scripts/alongkit/inference.py`, `tests/test_inference.py`.
- Remove the Pi refusal; add the map entry; build `models.json` (Decision 2) with `json.dumps(..., sort_keys=True)`; add `home_files` / `home_env` to `Launch` (defaults keep every other runtime unchanged); `Launch.__repr__` lists only file names.
- Tests: generated JSON for keyless and secret endpoints contains no secret value; `secret_env` holds the key under the variable named in `apiKey`; refusal without `openai-chat`.

### Step 3: Run-scoped home in `PiRunner` (REQ-1)
- **Files**: `scripts/alongkit/runtime_home.py`, `scripts/alongkit/runner/pi.py`, `tests/test_runtime_home.py`, `tests/test_runtime_adapters.py`.
- `prepare_pi_home()` per Decision 3; `PiRunner.execute_run()` override; `build_command()` merges `Launch.args` (`--provider along-local`) and `--model`.
- Tests (temp `ALONG_HOME`, fake installed `along_hook.py`, mocked process): during the run the child env `PI_CODING_AGENT_DIR` holds `models.json` and `extensions/along-gates.ts`; afterwards the dir is gone (also when the mocked process raises); a sentinel `~/.pi/agent/models.json` under the fake home is byte-identical before and after; dry run creates no directory.

### Step 4: `along inference env --runtime pi` (acceptance 1)
- **Files**: `scripts/alongkit/commands/inference.py`, `tests/test_inference_cli.py`.
- Decision 4 for `--format json|sh|ps1`; output scrubbed with `scrub_literal_secrets` as today.

### Step 5: Docs and live check
- **Files**: `docs/topic--local-inference.md`.
- Replace the Pi note at line 88 and the refusal row at line 86 with the Pi row (wire API, `models.json`, `PI_CODING_AGENT_DIR`, hooks copied into the run home). Run `along kb-sync`.
- Live (opt-in, `ALONG_LIVE_INFERENCE=1`, test home from Order 16): `along run pi --adhoc -p "Reply with OK"` reaches the local llama.cpp endpoint (server log shows the request) with no OpenAI credentials in the environment.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_home.py tests/test_inference.py tests/test_inference_cli.py tests/test_runtime_adapters.py tests/test_hooks_pi.py -q`
- `python .along/scripts/test.py -q`.
- Opt-in live per Step 5.
- `along lint`, `along sanitize`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 Pi configured through its custom provider mechanism in a run-scoped `PI_CODING_AGENT_DIR`, global `~/.pi/agent/models.json` untouched | 1, 2, 3, 4 |
| REQ-2 key values redacted in `Launch`, dry run, transcripts and temp files (`api_key: "${NAME}"` after Order 7) | 1, 2, 3, 5 |

## Risks & Edge Cases
- **Pi ignores `apiKey` as a variable name**: handled by refusal for keyed endpoints (Decision 2), never by writing the secret.
- **Hooks missing in the run home** would make Pi runs fail open; `prepare_pi_home()` raises when `install_pi_hooks()` does not return `installed` / `present`.
- **Persistent `env` directory** (Decision 4) holds only non-secret files; it is under `ALONG_HOME`, which hermetic tests already redirect.
- **Pi's `models.json` schema changes** between versions: Step 1 pins the observed version in `PiRunner.cli_version` (currently `"0.55.0"` in `runner/pi.py` line 88, while the ticket measured 1.8.0; update it).

## Open questions for the operator
- **Standalone vs merged** (ticket question): standalone child of feat--harness-config-only-routing, implemented after its Phase A. Default: as decided.
- **`along inference env --runtime pi` directory**: stable non-secret dir `<ALONG_HOME>/inference/pi/<endpoint>/`. Default: yes (alternative: refuse `env` for Pi and point to `along inference launch pi`).
