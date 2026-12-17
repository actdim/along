# Plan: Codex headless runs - isolated `CODEX_HOME` with hooks, no Guardian Review, container sandbox mode

Execution Mode: Role-Based
Order: 18
Depends on: debt--compose-style-env-references (Order 7, `resolve_endpoint_key()` returns the key variable name from `api_key: "${NAME}"`), feat--repo-test-along-home (Order 16, test home for live checks), bug--linux-container-acp-hook-gaps (Order 17, `ALONG_CONTAINER=1` marker and Node 22 image)
Touches: `scripts/alongkit/runtime_home.py` (new), `scripts/alongkit/runner/codex.py`, `tests/conformance/acp_probe.py`, `tests/test_runtime_home.py` (new), `tests/test_runtime_adapters.py`, `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`

## Problem & Root Cause (verified in code)

- **No ACP bridge code exists yet**: `git grep -i acp -- scripts` finds nothing. `AcpBridge` / `AcpRunner` named in REQ-1 are planned in feat--acp-runtime-bridge (Order 23, `scripts/alongkit/acp/`, `scripts/alongkit/runner/acp_runner.py`, registry `RuntimeSpec`). The ticket text is stale on this point. This plan therefore fixes the two Codex paths that exist today (the one-shot `CodexRunner` and the ACP probe) and ships the Codex home / mode logic as a library that Order 23 consumes.
- **Isolated `CODEX_HOME` has no hooks**: `tests/conformance/acp_probe.py` `run_probe()` (line 614) creates `tempfile.mkdtemp(prefix="along-acp-codex-")` and writes only `config.toml` from `_codex_acp_config_toml()` (line 580); no `hooks.json`, so `hook_events: []`. The function also reads `ep.api_key_env`, which Order 7 removes.
- **Guardian Review**: the probe only calls `session/set_mode` when `--mode` is passed (line 672), so codex-acp stays in its default `agent` (Auto review) mode, which sends `response_format` + `tools` and gets HTTP 400 from llama.cpp.
- **One-shot runner shares the user's Codex home**: `scripts/alongkit/runner/codex.py` passes `CODEX_HOME` through from the host (`RUNTIME_ENV_ALLOW`, line 29) and routes inference only through `-c model_provider=...` args (`inference.runtime_launch()`, inference.py lines 397-412). The user's `~/.codex/config.toml` and `auth.json` stay visible to the child, and hook trust depends on interactive `/hooks` state in that home.
- **Sandbox**: `CodexRunner.role_args()` (line 44) always returns `["--sandbox", "workspace-write"]`; inside the unprivileged Along container `workspace-write` needs bwrap user namespaces, which `security_opt: no-new-privileges:true` (environment.py line 297) and the default kernel setting do not give.
- **Hook installer can target any home**: `hooks/config.py` `install_codex_hooks(..., is_global=True, target_home=...)` (line 1370) writes `hooks.json` into a given directory, so an isolated home can carry the Along hooks without touching `~/.codex`.

## Design / Decisions

1. **One library for runtime homes**: new `scripts/alongkit/runtime_home.py` with a context manager `temp_runtime_home(prefix) -> Iterator[str]` (creates under the process temp dir, `shutil.rmtree` on exit, also on exceptions) and Codex helpers:
   - `codex_config_toml(endpoint, launch) -> str` (moved from the probe; the key variable comes from `launch.secret_refs` / Order-7 `resolve_endpoint_key()`, never from `api_key_env`; no secret value is ever written, only `env_key = "<NAME>"`).
   - `prepare_codex_home(home, endpoint, launch, *, repo_root) -> None`: writes `config.toml` and calls `install_codex_hooks(repo_root=repo_root, is_global=True, target_home=home)`; raises if the hook install status is `failed` (fail closed).
   - `codex_sandbox_mode(environ) -> str`: `"danger-full-access"` (one-shot `--sandbox`) / `"agent-full-access"` (ACP mode) when `ALONG_CONTAINER == "1"`, else `"workspace-write"` for both. Along never selects the ACP `agent` (Auto review) mode for Codex.
   feat--pi-custom-endpoint-support (Order 20) adds its Pi helpers to the same module.
2. **Q1 hook trust (default)**: do not seed `hooks.state.<key>.trusted_hash`. The hash is internal, undocumented Codex state; writing it means reverse-engineering a security control and would break silently on a Codex update. Instead:
   - One-shot `codex exec` with an isolated home runs with `--dangerously-bypass-hook-trust` (the spike's verified fallback). Step 2 checks at run time that the installed Codex accepts the flag (`codex exec --help` parsed once, cached per binary path and version); if it does not, the runner refuses with a clear error instead of running without hooks.
   - Codex over ACP with an isolated home stays blocked until upstream codex-acp lists `"source": "user"` hooks: `runtime_home.CODEX_ACP_HOOKS_TRUSTED = False` is the contract Order 23 reads to keep Codex on the one-shot transport. The probe reports the gap instead of hiding it.
3. **Q2 Docker bwrap (default)**: inside the Along container (`ALONG_CONTAINER=1`, set by Order 17) Codex runs with full access and relies on the container boundary plus `init-firewall.sh`. No userns sysctl requirement on hosts. Outside the container nothing changes.
4. **Q3 mode forcing (default)**: yes, unconditionally: whenever Along drives Codex through an Along inference endpoint (which feat--harness-config-only-routing makes the only path), the probe and later `AcpRunner` set the mode from `codex_sandbox_mode()`; `agent` is never used.
5. **The one-shot runner gets the isolated home too**: with `--inference`, `CodexRunner.execute_run()` wraps the parent call in `temp_runtime_home("along-codex-")`, prepares it, sets `env_overrides["CODEX_HOME"]`, and adds `--dangerously-bypass-hook-trust`. This also removes the user's `auth.json` from the child's view, which feat--harness-config-only-routing (Order 19) relies on for Codex.

## Steps

### Step 1: `runtime_home` library (REQ-1, REQ-2 groundwork)
- **Files**: `scripts/alongkit/runtime_home.py` (new), `tests/test_runtime_home.py` (new).
- Implement Decision 1. Library-module guard (`if __name__ == "__main__": raise SystemExit(...)`) as in `inference.py`.
- Tests (hermetic, temp `ALONG_HOME`, fake `along_hook.py` under `<ALONG_HOME>/bin/` as `tests/test_init_hook_commands.py` does): the generated `config.toml` contains `model_provider = "along-local"`, `wire_api = "responses"`, `env_key = "<NAME>"` and no secret value; `hooks.json` exists with Along `PreToolUse` / `Stop` entries; the dir is removed after the `with` block and after an exception; `codex_sandbox_mode()` for both values of `ALONG_CONTAINER`; a failing hook install raises.

### Step 2: One-shot `CodexRunner` on an isolated home (REQ-2, REQ-3)
- **Files**: `scripts/alongkit/runner/codex.py`, `tests/test_runtime_adapters.py`.
- `role_args()` uses `codex_sandbox_mode(os.environ)`.
- When `self.inference` is set: `execute_run()` prepares the temp home (Decision 5), adds `--dangerously-bypass-hook-trust` to the `exec` argv, and removes the home afterwards. Dry run prepares nothing on disk and shows `CODEX_HOME=<temp, created at run>` in the redacted env.
- Flag probe: `_supports_hook_trust_bypass(binary)` runs `codex exec --help` once (`proc.run_capture`, 10 s timeout) and caches by `(binary, cli_version)`; missing flag -> `RuntimeError("codex <version> lacks --dangerously-bypass-hook-trust; refusing to run without Along hooks")`.
- Tests: command contains the flag and `--sandbox danger-full-access` under `ALONG_CONTAINER=1`; child env `CODEX_HOME` points at a dir that holds `config.toml` + `hooks.json` during the (mocked) process run and is gone afterwards; refusal path when `--help` lacks the flag; host `CODEX_HOME` is not passed through when inference is set.

### Step 3: ACP probe uses the library and never Auto review (REQ-1, REQ-2)
- **Files**: `tests/conformance/acp_probe.py`.
- Replace `_codex_acp_config_toml()` and the inline `mkdtemp` with `runtime_home.temp_runtime_home()` + `prepare_codex_home()` (hooks included); remove the dir in the existing `finally`.
- For `runtime == "codex"` with `--inference` and no explicit `--mode`, call `session/set_mode` with `codex_sandbox_mode()`; record `summary["mode_set"]`.
- When the run made tool calls but `hook_events` is empty, set `summary["hook_gap"] = "codex-acp skips untrusted user hooks in an isolated CODEX_HOME"` so the fail-open is visible in fixtures.

### Step 4: Docs and the Order 23 contract (REQ-3)
- **Files**: `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`.
- Codex section: isolated `CODEX_HOME` (config + hooks, removed after the run), `--dangerously-bypass-hook-trust` on one-shot, never `agent` mode, `danger-full-access` / `agent-full-access` only inside the Along container and why (bwrap userns).
- Orchestration: Codex transport stays one-shot while `CODEX_ACP_HOOKS_TRUSTED` is false. Run `along kb-sync`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_home.py tests/test_runtime_adapters.py tests/test_acp_probe_logger.py tests/test_inference.py -q`
- `python .along/scripts/test.py -q`.
- Opt-in live on the maintainer machine (`ALONG_LIVE_INFERENCE=1`, test home from Order 16): `along run codex --inference --adhoc -p "<deny scenario brief>"` shows a `projection_protection` deny in the ledger and no HTTP 400; `acp_probe.py run --runtime codex --scenario create --inference --along-home tests/along-home` completes tool calls without HTTP 400 and reports `hook_gap`.
- Opt-in Docker (`ALONG_DOCKER_TESTS=1`): the same one-shot run inside the Order 17 image finishes tool calls (no `bwrap` error).
- `along lint`, `along sanitize`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 `workspace-write` (never `agent`) for Codex on Along inference endpoints; `AcpBridge` part delivered as library contract for Order 23 | 1, 3, 4 |
| REQ-2 trusted hook config or one-shot fallback for headless / isolated runs | 1, 2, 3 |
| REQ-3 handle unprivileged `bwrap` in Linux containers | 1, 2, 4 |

## Risks & Edge Cases
- **Flag name drift**: Codex may rename `--dangerously-bypass-hook-trust`; the run-time `--help` probe turns that into a refusal, never a silent fail-open.
- **`danger-full-access` scope**: only when `ALONG_CONTAINER=1`, which only the Along image sets; a user exporting it on a host would widen Codex's sandbox. Documented; `along doctor` could warn when it is set outside a container (follow-up if wanted).
- **Hook install reads `ALONG_HOME`**: `install_codex_hooks` resolves the installed `along_hook.py`; in tests that is the temp `ALONG_HOME` from Order 9.
- **Order 23 must honour the contract**: this plan cannot edit feat--acp-runtime-bridge; the final report asks the coordinator to carry `CODEX_ACP_HOOKS_TRUSTED` and `codex_sandbox_mode()` into that plan.

## Open questions for the operator
- **Q1**: no trust-hash seeding; one-shot `--dangerously-bypass-hook-trust` on an isolated home with Along hooks; Codex over ACP stays off until upstream fixes `_codex/hooks/list`. Default: yes.
- **Q2**: full-access mode only inside the Along container, relying on container + firewall isolation. Default: yes.
- **Q3**: never use the ACP `agent` mode for Codex driven by Along. Default: yes, unconditional.
