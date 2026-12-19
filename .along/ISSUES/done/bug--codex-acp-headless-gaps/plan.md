# Plan: Codex headless runs - isolated `CODEX_HOME` with hooks, no Guardian Review, container sandbox mode

Execution Mode: Role-Based
Order: 18
Depends on: debt--compose-style-env-references (Order 7, `resolve_endpoint_key()` returns the key variable name from `api_key: "${NAME}"`), feat--repo-test-along-home (Order 16, test home for live checks), bug--linux-container-acp-hook-gaps (Order 17, `ALONG_CONTAINER=1` marker and Node 22 image), debt--docker-config-and-env-file (Order 17b, in the ticket's `blocked_by`; final image layout for the opt-in Docker run)
Touches: `scripts/alongkit/runtime_home.py` (new), `scripts/alongkit/runner/codex.py`, `tests/conformance/acp_probe.py`, `tests/test_runtime_home.py` (new), `tests/test_runtime_adapters.py`, `tests/test_acp_probe_logger.py`, `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`

## Problem & Root Cause (verified in code)

- **No ACP bridge code exists yet**: `git grep -i acp -- scripts` finds nothing. `AcpBridge` / `AcpRunner` named in REQ-1 are planned in feat--acp-runtime-bridge (Order 23, `scripts/alongkit/acp/`, `scripts/alongkit/runner/acp_runner.py`, registry `RuntimeSpec`). The ticket text is stale on this point. This plan therefore fixes the two Codex paths that exist today (the one-shot `CodexRunner` and the ACP probe) and ships the Codex home / mode logic as a library that Order 23 consumes.
- **Isolated `CODEX_HOME` has no hooks**: `tests/conformance/acp_probe.py` `run_probe()` (line 614) creates `tempfile.mkdtemp(prefix="along-acp-codex-")` and writes only `config.toml` from `_codex_acp_config_toml()` (line 580); no `hooks.json`, so `hook_events: []`. The function also reads `ep.api_key_env`, which Order 7 removes.
- **Guardian Review**: the probe only calls `session/set_mode` when `--mode` is passed (line 673), so codex-acp stays in its default `agent` (Auto review) mode, which sends `response_format` + `tools` and gets HTTP 400 from llama.cpp.
- **One-shot runner shares the user's Codex home**: `scripts/alongkit/runner/codex.py` passes `CODEX_HOME` through from the host (`RUNTIME_ENV_ALLOW`, line 29) and routes inference only through `-c model_provider=...` args (`inference.runtime_launch()` line 345, Codex branch lines 397-412). The user's `~/.codex/config.toml` and `auth.json` stay visible to the child, and hook trust depends on interactive `/hooks` state in that home.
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
5. **The one-shot runner gets the isolated home too**: with `--inference`, `CodexRunner.execute_run()` wraps the parent call in `temp_runtime_home("along-codex-")`, prepares it, sets `self._runtime_home_env["CODEX_HOME"]`, and adds `--dangerously-bypass-hook-trust`. `_runtime_home_env` is a NEW `BaseRunner` attribute introduced by this plan (`{}` in `__init__`; `build_env()` applies it after `env_overrides` and before `Launch.env` / `secret_env`; cleared in a `finally` after the run). It is NOT `env_overrides`: Order 19 strips routing variables from `env_overrides` and keeps `_runtime_home_env` (decided 2026-12-18 to resolve the 18/19 conflict; Order 20 uses the same attribute for `PI_CODING_AGENT_DIR`). This also removes the user's `auth.json` from the child's view, which feat--harness-config-only-routing (Order 19) relies on for Codex.

## Steps

### Step 1: `runtime_home` library (REQ-1, REQ-2 groundwork)
- **Files**: `scripts/alongkit/runtime_home.py` (new), `tests/test_runtime_home.py` (new).
- Implement Decision 1. Library-module guard (`if __name__ == "__main__": raise SystemExit(...)`) as in `inference.py`.
- Tests (hermetic, temp `ALONG_HOME`, fake `along_hook.py` under `<ALONG_HOME>/bin/` as `tests/test_init_hook_commands.py` does): the generated `config.toml` contains `model_provider = "along-local"`, `wire_api = "responses"`, `env_key = "<NAME>"` and no secret value; `hooks.json` exists with Along `PreToolUse` / `Stop` entries; the dir is removed after the `with` block and after an exception; `codex_sandbox_mode()` for both values of `ALONG_CONTAINER`; a failing hook install raises.
- Exact public API of `scripts/alongkit/runtime_home.py`:
  - `@contextlib.contextmanager def temp_runtime_home(prefix: str) -> Iterator[str]` (`tempfile.mkdtemp(prefix=prefix)`, `shutil.rmtree(path, ignore_errors=True)` in `finally`).
  - `def codex_config_toml(endpoint: inference.Endpoint, launch: inference.Launch) -> str`: body moved from `acp_probe._codex_acp_config_toml()` (acp_probe.py line 580) with the `ep.api_key_env` fallback (line 585) deleted; key name order: `next(iter(launch.secret_refs.values()))`, else `next(iter(launch.env))`, else `inference.DEFAULT_CODEX_KEY_ENV`.
  - `def prepare_codex_home(home: str, endpoint: inference.Endpoint, launch: inference.Launch, *, repo_root: str) -> None`: writes `<home>/config.toml`, calls `hooks.config.install_codex_hooks(repo_root=repo_root, is_global=True, target_home=home)` (hooks/config.py line 1370); if the returned status is `"failed"` raise `RuntimeError(f"cannot install Along hooks into isolated CODEX_HOME: {msg}")`.
  - `def codex_sandbox_mode(environ: Mapping[str, str], *, transport: str = "oneshot") -> str`: `ALONG_CONTAINER == "1"` -> `"danger-full-access"` for `transport="oneshot"`, `"agent-full-access"` for `transport="acp"`; otherwise `"workspace-write"` for both. Any other `transport` raises `ValueError`.
  - `CODEX_ACP_HOOKS_TRUSTED: Final[bool] = False`.
- Test methods in `tests/test_runtime_home.py` (class `TestRuntimeHome`; fixtures: `hermetic.along_home(self)` from Order 10, a fake `<ALONG_HOME>/bin/along_hook.py`, `inference.Endpoint(name="t", base_url="http://127.0.0.1:8080", model="m", context=4096, ...)` and `inference.Launch(env={}, secret_env={"T_KEY": "sk-secret"}, secret_refs={"T_KEY": "T_KEY"})`):
  - `test_config_toml_uses_env_key_not_value`: text contains `env_key = "T_KEY"`, `wire_api = "responses"`, `base_url = "http://127.0.0.1:8080/v1"`; `"sk-secret" not in text`.
  - `test_prepare_codex_home_writes_config_and_hooks`: `config.toml` and `hooks.json` exist; `hooks.json` has `PreToolUse` and `Stop` entries whose command contains `along_hook.py`.
  - `test_temp_home_removed_on_exit_and_on_error`: path gone after a normal `with` and after `raise ValueError` inside it.
  - `test_sandbox_mode_matrix`: the four `(ALONG_CONTAINER, transport)` combinations above; `transport="x"` raises `ValueError`.
  - `test_hook_install_failure_raises`: `install_codex_hooks` patched to return `("failed", "boom")` -> `RuntimeError` naming `boom`.

### Step 2: One-shot `CodexRunner` on an isolated home (REQ-2, REQ-3)
- **Files**: `scripts/alongkit/runner/codex.py`, `tests/test_runtime_adapters.py`.
- `role_args()` uses `codex_sandbox_mode(os.environ)`.
- When `self.inference` is set: `execute_run()` prepares the temp home (Decision 5), adds `--dangerously-bypass-hook-trust` to the `exec` argv, and removes the home afterwards. Dry run prepares nothing on disk and shows `CODEX_HOME=<temp, created at run>` in the redacted env.
- Flag probe: `_supports_hook_trust_bypass(binary)` runs `codex exec --help` once (`proc.run_capture`, 10 s timeout) and caches by `(binary, cli_version)`; missing flag -> `RuntimeError("codex <version> lacks --dangerously-bypass-hook-trust; refusing to run without Along hooks")`.
- Tests: command contains the flag and `--sandbox danger-full-access` under `ALONG_CONTAINER=1`; child env `CODEX_HOME` points at a dir that holds `config.toml` + `hooks.json` during the (mocked) process run and is gone afterwards; refusal path when `--help` lacks the flag; host `CODEX_HOME` is not passed through when inference is set.
- Code anchors (verified 2026-12-18): `CodexRunner` line 19, `RUNTIME_ENV_ALLOW` line 29 (holds `CODEX_HOME`), `role_args()` line 44 (returns `["--sandbox", "workspace-write"]` at line 50), `build_command()` line 52 (`cmd.extend(self._inference_args())` at line 72). `CodexRunner` has NO `execute_run`; it inherits `BaseRunner.execute_run()` (runner/base.py line 408; dry-run branch line 500; `env_overrides` applied at line 321). `self.inference` is an `inference.Launch` (base.py line 160) and carries only `endpoint_name`, not the `Endpoint`.
- Exact changes:
  - `role_args()`: `return ["--sandbox", runtime_home.codex_sandbox_mode(os.environ, transport="oneshot")]`.
  - `build_command()`: when `self.inference is not None`, insert `--dangerously-bypass-hook-trust` right after `"exec"`.
  - New override `CodexRunner.execute_run(self, brief, **kwargs)` with the same signature as base line 408: if `self.inference is None` or the effective dry run is true, `return super().execute_run(...)` unchanged (dry run sets `self.env_overrides["CODEX_HOME"] = "<temp, created at run>"` only for display). Otherwise call `_supports_hook_trust_bypass(self.resolve_binary())`, resolve the endpoint with `inference.resolve(self.inference.endpoint_name)` (no `ensure`), then `with runtime_home.temp_runtime_home("along-codex-") as home: runtime_home.prepare_codex_home(home, ep, self.inference, repo_root=self.repo_root); self.env_overrides["CODEX_HOME"] = home; return super().execute_run(...)`, and `self.env_overrides.pop("CODEX_HOME", None)` in `finally`.
  - `_supports_hook_trust_bypass(binary: str) -> bool`: module-level cache `dict[tuple[str, str], bool]` keyed by `(binary, cli_version)`; runs `proc.run_capture([binary, "exec", "--help"], timeout=10)` (proc.py line 105); True when `"--dangerously-bypass-hook-trust"` is in stdout+stderr.
- Test methods (`tests/test_runtime_adapters.py`, next to `test_codex_command_line_and_flags` line 71; fixtures: `hermetic.along_home(self)`, fake hook script, `proc.run_capture` / subprocess patched, no real `codex` binary):
  - `test_codex_container_sandbox_and_trust_flag`: with `ALONG_CONTAINER=1` and a Launch set, argv contains `--sandbox danger-full-access` and `--dangerously-bypass-hook-trust`; without `ALONG_CONTAINER`, `--sandbox workspace-write`.
  - `test_codex_isolated_home_lifecycle`: inside the patched process call, `env["CODEX_HOME"]` exists and holds `config.toml` + `hooks.json` and differs from a host `CODEX_HOME` set in `os.environ`; after the run the dir is gone, `runner._runtime_home_env` is empty and `runner.env_overrides` never held `CODEX_HOME`.
  - `test_codex_refuses_without_trust_bypass_flag`: `--help` output lacks the flag -> `RuntimeError` whose text contains `refusing to run without Along hooks`; no process started.
  - `test_codex_dry_run_creates_no_home`: dry run result shows `CODEX_HOME=<temp, created at run>` and no `along-codex-*` dir appears in the temp root.
  - `test_codex_without_inference_unchanged`: no Launch -> no trust flag, no temp home, host `CODEX_HOME` passes through as today.

### Step 3: ACP probe uses the library and never Auto review (REQ-1, REQ-2)
- **Files**: `tests/conformance/acp_probe.py`.
- Replace `_codex_acp_config_toml()` (line 580) and the inline `mkdtemp` (`run_probe()` lines 624-635) with `runtime_home.temp_runtime_home()` + `prepare_codex_home()` (hooks included); remove the dir in the existing `finally` (lines 722-723).
- For `runtime == "codex"` with `--inference` and no explicit `--mode`, call `session/set_mode` (existing call line 673) with `codex_sandbox_mode(os.environ, transport="acp")`; record `summary["mode_set"]`.
- Put the two decisions in pure module-level helpers so they are unit-testable without starting `AcpClient` (line 339): `_codex_probe_mode(runtime: str, inference: bool, explicit_mode: str | None, environ: Mapping[str, str]) -> str | None` (returns `explicit_mode` when given; `codex_sandbox_mode(environ, transport="acp")` for `runtime == "codex"` with inference; else None) and `_hook_gap(runtime: str, tool_calls: int, hook_events: list) -> str | None`. `run_probe()` calls both.
- Tests in `tests/test_acp_probe_logger.py` (it already loads the probe module via `importlib`): `test_codex_probe_mode_defaults_to_workspace_write` (codex + inference + no mode + empty environ -> `"workspace-write"`; `ALONG_CONTAINER=1` -> `"agent-full-access"`; explicit `"x"` -> `"x"`; `claude` -> None) and `test_hook_gap_reported_when_tools_without_hooks` (`("codex", 2, [])` -> the gap text; `("codex", 2, [{}])` -> None; `("codex", 0, [])` -> None).
- Interaction with feat--repo-test-along-home (Order 16): that plan adds `--along-home` and a `global_dir` pass-through in `_prepare_probe_inference()`; keep both; this step only replaces the Codex home code.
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

## Decisions taken
- **Q1**: no trust-hash seeding; one-shot `--dangerously-bypass-hook-trust` on an isolated home with Along hooks; Codex over ACP stays off until upstream fixes `_codex/hooks/list` (`CODEX_ACP_HOOKS_TRUSTED = False`). (default, operator may override)
- **Q2**: full-access mode only inside the Along container (`ALONG_CONTAINER=1`), relying on container + firewall isolation; no userns sysctl requirement. (default, operator may override)
- **Q3**: never use the ACP `agent` mode for Codex driven by Along, unconditionally. (default, operator may override)
- **Endpoint for the one-shot home**: `CodexRunner` re-resolves the `Endpoint` from `self.inference.endpoint_name` via `inference.resolve()` (no `ensure`), because `Launch` does not carry the `Endpoint`. (default, operator may override)
- **Routing rule scope** (operator decision 2026-12-18): the isolated `CODEX_HOME` applies only to Codex processes Along itself starts (`along run`, orchestrator, probe), never to a user's interactive `codex`.

## Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_home.py -q` -> pass (Step 1).
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_runtime_adapters.py tests/test_inference.py -q` -> pass (Step 2).
3. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_acp_probe_logger.py -q` -> pass (Step 3).
4. `git grep -n "api_key_env" -- tests/conformance/acp_probe.py scripts/alongkit/runtime_home.py` -> no output.
5. Opt-in live and Docker runs from the Verification Plan (maintainer machine; needed for AC1/AC2 sign-off).
6. `along lint docs/topic--local-inference.md docs/topic--multi-runtime-orchestration.md` -> clean; `along sanitize` -> clean; `along kb-sync`.

## Definition of done
- [x] AC1: Codex on a local inference endpoint never uses ACP `agent` mode: `test_codex_probe_mode_defaults_to_workspace_write`, `test_sandbox_mode_matrix`; opt-in probe run shows no HTTP 400 (opt-in `ALONG_LIVE_INFERENCE=1` probe not run in this environment).
- [x] AC2: headless / Docker Codex never fails open: one-shot runs carry Along hooks in an isolated `CODEX_HOME` with `--dangerously-bypass-hook-trust` (`test_codex_isolated_home_lifecycle`, `test_codex_container_sandbox_and_trust_flag`), refuse when the flag is missing (`test_codex_refuses_without_trust_bypass_flag`), and the probe reports `hook_gap` for ACP (`test_hook_gap_reported_when_tools_without_hooks`); opt-in run shows a `projection_protection` deny in the ledger (opt-in live/Docker runs not executed in this environment).
- [x] AC3: commands 1-4 and 6 pass.
- [x] `CODEX_ACP_HOOKS_TRUSTED` and `codex_sandbox_mode()` exist for feat--acp-runtime-bridge (Order 23) to consume.

## Do not
- Do not write `hooks.state.<key>.trusted_hash` or any other undocumented Codex trust state.
- Do not create `scripts/alongkit/acp/` or `runner/acp_runner.py` (Order 23).
- Do not touch the real `~/.codex`; always `target_home=<temp home>`; do not read or copy the user's `auth.json`.
- Do not set `danger-full-access` / `agent-full-access` outside `ALONG_CONTAINER=1`.
- Do not change `inference.runtime_launch()` (Codex `-c` args stay) or `api_key` semantics (Order 7); do not add Pi helpers to `runtime_home.py` (Order 20).
- Do not edit the Dockerfile (Orders 17 / 17b) or `--along-home` handling in the probe (Order 16).
- Do not edit existing tests to make them pass; do not hand-edit projections.
