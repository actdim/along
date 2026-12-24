# Plan: bug--otlp-endpoint-env-resolution

Execution Mode: Direct (3 source files, one subsystem: telemetry config resolution).

## Context
- `scripts/alongkit/telemetry/otlp.py::resolve_telemetry_config` (line 68) reads `os.environ` only and uses `OTEL_EXPORTER_OTLP_ENDPOINT` verbatim.
- `scripts/alongkit/commands/telemetry.py::_get_active_telemetry_endpoint` (line 25) is a second resolver: appends `/v1/traces` unconditionally, ignores repo config. `_test_endpoint_connectivity` (line 40) sends no auth headers; `_telemetry_status` prints HTTP 401 as "connected". `along_exec.py:55` re-exports `_get_active_telemetry_endpoint` (tests import it from there).
- `envcfg.load_env_vars(repo_root)` gives `os.environ` > `.along/.env` > `~/.along/.env` (`ALONG_HOME`-aware). The test runner (`testenv.start_run`) points `ALONG_HOME` at an isolated home, so reading the host `.env` is hermetic in the suite, except in tests that patch `os.environ` with `clear=True` and drop `ALONG_HOME`.

## Steps
1. `otlp.py`:
   - Add `traces_endpoint_from_env(env: Mapping[str, str]) -> str | None`: `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` verbatim; else `OTEL_EXPORTER_OTLP_ENDPOINT` with `/v1/traces` appended unless it already ends with `/v1/traces`; else None.
   - `resolve_telemetry_config` builds `env = envcfg.load_env_vars(repo_root=root)` once (root found as today, before env lookup) and reads every `OTEL_*` / `ALONG_OPENOBSERVE_*` value from it. Endpoint precedence stays: OTEL env, `ALONG_OPENOBSERVE_ENDPOINT`, repo config, default. `ALONG_OPENOBSERVE_ENDPOINT` stays verbatim (it is a full URL by its own docs).
2. `commands/telemetry.py`:
   - `_get_active_telemetry_endpoint(explicit, repo_root=None)`: explicit > `ALONG_TELEMETRY_ENDPOINT` (env or `.env`) > `resolve_telemetry_config(repo_root)["endpoint"]`. Keeps the documented order (`TRACES_ENDPOINT`, `ALONG_TELEMETRY_ENDPOINT`, `OTEL_EXPORTER_OTLP_ENDPOINT`, default): `TRACES_ENDPOINT` is checked first, as now.
   - `_test_endpoint_connectivity(endpoint, headers, timeout)` sends the resolved headers. Result gains a state: `connected` (2xx/4xx other than 401/403, as today), `auth-failed` (401/403), `unreachable`. Text output: `[authentication rejected (HTTP 401): check OTEL_EXPORTER_OTLP_HEADERS]`; JSON keeps `connected` and adds `"auth_ok": bool`.
   - `_telemetry_flush` passes `repo_root` so the exporter resolves headers from the same `.env` chain.
3. Tests (`tests/test_telemetry_otlp.py`, `tests/test_along_exec.py`):
   - New: `.env` in a temp `ALONG_HOME` is read; `os.environ` beats `.along/.env` beats `~/.along/.env`; base URL gets `/v1/traces`; full URL and `TRACES_ENDPOINT` verbatim; status probe sends `Authorization` (local `http.server` capturing headers) and reports 401 as auth failure.
   - Hermeticity (REQ-4): the existing `clear=True` telemetry tests get `ALONG_HOME` set to a temp dir in the same patch, so they never fall back to the real `~/.along`. Their asserted values do not change.
4. Docs: `docs/topic--multi-runtime-orchestration.md` 5.1 (base URL per spec, `.env` chain, full URL still accepted); `docs/topic--agent-run-protocol.md` status section (auth state). Regenerate `llms-full.txt` through the KB sync if it is generated; `along kb sync --check`.

## Verify
- `python .along/scripts/test.py` (full suite).
- Manual: `along telemetry status` against the local OpenObserve shows `http://127.0.0.1:5080/api/default/v1/traces` and a 2xx probe; a probe span sent through `OTLPExporter` is found in OpenObserve.

## Out of scope
- OTLP/gRPC (`feat--otlp-grpc-transport`, v5.1).
