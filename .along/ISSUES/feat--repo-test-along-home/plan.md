# Plan: Repo-tracked `tests/along-home/` test config and Docker host-port plumbing

Execution Mode: Role-Based
Order: 16
Depends on: debt--compose-style-env-references (Order 7, `${VAR}` interpolation and plain `api_key`), debt--unified-repo-config-yaml (Order 8, shared `yamlcfg` engine under `hostconfig`), bug--test-runs-pollute-global-diagnostics (Order 9, `testenv.start_run` / `seed_home`), debt--test-temp-dir-leak (Order 10, `hermetic.along_home` per-test helper)
Touches: `tests/along-home/config.yaml` (new), `tests/along-home/.env.example` (new), `tests/support/along_home.py` (new), `tests/support/local_inference.py`, `tests/conformance/acp_probe.py`, `docker/init-firewall.sh`, `docker/entrypoint.sh`, `scripts/alongkit/environment.py`, `tests/test_docker_scripts.py`, `tests/test_docker_image_integration.py`, `tests/test_along_home_config.py` (new), `docs/topic--local-inference.md`, `docs/topic--autonomous-environment.md`

## Problem & Root Cause (verified in code)

- There is no test host config in the repository. Live tests resolve endpoints from the operator's own host config: `tests/support/local_inference.py` `require_local_inference()` (line 19) calls `inference.resolve(endpoint_name)` with no `global_dir`, so `hostconfig.load_host_config()` reads `~/.along/config.yaml` (or whatever `ALONG_HOME` points at). The ACP probe does the same: `tests/conformance/acp_probe.py` `_prepare_probe_inference()` (line 601) calls `along_inference.resolve(ep_name)` and `ensure(ep)` against the personal host config.
- Docker has no way to receive a test config: `scripts/alongkit/environment.py` `generate_compose_yaml()` (line 265) mounts only `repo`, `claude_auth`, `opencode_auth`, `cache` volumes; nothing reaches `/home/along/.along/config.yaml`. `tests/test_docker_image_integration.py` (line 68) starts the image with `docker run -d ... -e ALONG_EXTRA_EGRESS=example.org` and no `--add-host`.
- The firewall only opens ports 80 and 443: `docker/init-firewall.sh` adds one rule `-m set --match-set along-allow dst -m multiport --dports 80,443 -j ACCEPT`. Host names and CIDRs from `--allow-file` are validated by `HOST_RE='^[A-Za-z0-9.-]+$'` / `CIDR_RE`, so an entry such as `host.docker.internal:8080` is rejected today. `docker/entrypoint.sh` builds the allow file from the comma list `ALONG_EXTRA_EGRESS`. `environment.validate_egress_host()` (line 75) applies the same `HOST_RE` / `CIDR_RE` on the Python side.
- `.gitignore` already ignores `.env` and `*.env` at any depth, so `tests/along-home/.env` is ignored without a new rule, while `.env.example` is not matched (it does not end in `.env`). No ignore change is needed; a test will pin this.
- Writable runtime state: `hostconfig.load_host_config(migrate=True)` (line 1072) may write the config and `.env` during migration, and diagnostics / session code writes under `ALONG_HOME`. Pointing `ALONG_HOME` straight at `tests/along-home/` would dirty the tracked folder.

## Design / Decisions

1. **The test home (REQ-1)**: `tests/along-home/config.yaml` is a complete host config in final Order-7 syntax (Compose `${VAR}` / `${VAR:-default}`, plain `api_key: "${VAR}"`, no `${env:` and no `api_key_env`), so the host migration is a no-op on it and a read-only mount never needs a write. It is a separate config for tests; it never copies, slices or reads the operator's `~/.along/config.yaml`. `tests/along-home/.env.example` lists every variable the config references with safe empty or local defaults. `tests/along-home/.env` is the only repo-local `.env` and stays git-ignored.
2. **Named endpoints (Q3 default)**: explicit named endpoints, each with an overridable URL, instead of one endpoint with URL rewriting:
   - `host-local`: `base_url: "${ALONG_TEST_HOST_URL:-http://127.0.0.1:8080}"` (tests on the host against a llama.cpp server on the host).
   - `docker-local`: `base_url: "${ALONG_TEST_DOCKER_URL:-http://host.docker.internal:8080}"` (tests inside the container against the host server).
   - `container-local`: `base_url: "${ALONG_TEST_CONTAINER_URL:-http://127.0.0.1:8080}"` (server running inside the container).
   - `cloud-test`: `base_url: "${ALONG_TEST_CLOUD_URL:-https://api.deepseek.com}"`, `api_key: "${ALONG_TEST_CLOUD_API_KEY:-}"`. Only loaded and validated here; live cloud runs belong to feat--harness-config-only-routing (Order 19), which also owns health semantics for cloud endpoints.
   - `inference.default: "${ALONG_TEST_ENDPOINT:-host-local}"`; Docker runs set `ALONG_TEST_ENDPOINT=docker-local`.
   - `context` stays a YAML integer literal (`131072`), because an interpolated value is a string and `_validate_inference_endpoint()` (hostconfig.py line 548) requires an int. `model: "${ALONG_TEST_MODEL:-local}"`, `apis: [openai-chat, openai-responses, anthropic-messages]`, no `ensure` (the server is started by the developer; tests skip when it is down).
3. **Host runs: copy into a temp `ALONG_HOME` (Q2 default)**: no `config_dir` / `state_dir` split in `hostconfig`. The helper copies `config.yaml` and, if present, `.env` into a nested temp home under the Order 9 run root, so every write (migration, diagnostics, `.session/`, `.daemon/`, `envs/`) lands in the temp dir and `tests/along-home/` never changes.
4. **Source selection (REQ-2, Q4 default)**: Order 9 makes the test runner own `ALONG_HOME` for every test process, so "unless `ALONG_HOME` is explicitly overridden" cannot be detected from `ALONG_HOME` inside a test. The override is a dedicated variable `ALONG_TEST_HOME_SRC=<dir>` (a folder holding `config.yaml` and optional `.env`), default `tests/along-home/`. `acp_probe.py` gets `--along-home <dir>`; when the probe is driven by tests it passes `tests/along-home/`; a developer running the probe by hand keeps today's behavior (process `ALONG_HOME` or `~/.along`) unless `--along-home` is given.
5. **Order 9 interface used** (from `.along/ISSUES/bug--test-runs-pollute-global-diagnostics/plan.md`, D1): `scripts/alongkit/testenv.py` with `start_run()` (sets a run-scoped `ALONG_HOME=<run root>/along-home` and `ALONG_TEST_RUN_ROOT`), `seed_home(along_home, source_dir, files=("config.yaml", ".env"))` (copy-only, never writes the source) and `rmtree_robust()`. This plan does NOT seed the run-wide home (the default offline run must keep seeing no inference config); the live helper makes a nested home `<ALONG_TEST_RUN_ROOT>/live-home-XXXX`, calls `testenv.seed_home()` into it, and points `ALONG_HOME` at it only for the duration of the opt-in test (`mock.patch.dict(os.environ, ...)` plus `hostconfig.clear_cache()`). The nested home is removed by the run root cleanup.
6. **Firewall: explicit `host:port` entries (Q1 default)**: no shell-side parsing of `config.yaml` and no `ALONG_FIREWALL=off` for live tests. `ALONG_EXTRA_EGRESS` and `env.yaml` `egress_allowlist` accept `host`, `CIDR`, `host:port` and `CIDR:port`. A bare host keeps today's meaning (ports 80/443). A `:port` entry opens exactly that TCP port to the resolved IPs through a second ipset `along-allow-port` of type `hash:ip,port` (`hash:net,port` for CIDR). The Python test helper derives the `host:port` entry from the selected test endpoint (`urllib.parse.urlsplit(ep.base_url)`), so the config stays the single source of the port.
7. **`host.docker.internal` on Linux (REQ-4)**: Docker test runs pass `--add-host=host.docker.internal:host-gateway`; `generate_compose_yaml()` gets an optional `extra_hosts` list from `env.yaml` (validated `name:host-gateway` or `name:IPv4`) so `along env` can do the same. `getent ahostsv4` in `init-firewall.sh` resolves the `/etc/hosts` entry, so no firewall change is needed for name resolution.

## Steps

### Step 1: Test home files and loader test (REQ-1)
- **Files**: `tests/along-home/config.yaml` (new), `tests/along-home/.env.example` (new), `tests/test_along_home_config.py` (new).
- Write `config.yaml` per Decision 2 with a header comment: "Test host config for opt-in live and Docker tests. Not the operator's ~/.along/config.yaml. Secrets go in tests/along-home/.env (git-ignored), see .env.example."
- Write `.env.example` with `ALONG_TEST_ENDPOINT=`, `ALONG_TEST_HOST_URL=`, `ALONG_TEST_DOCKER_URL=`, `ALONG_TEST_CONTAINER_URL=`, `ALONG_TEST_CLOUD_URL=`, `ALONG_TEST_CLOUD_API_KEY=`, `ALONG_TEST_MODEL=` (empty values, defaults live in the config).
- `tests/test_along_home_config.py` (hermetic, default run): copies the folder to a temp dir, loads it with `hostconfig.load_host_config(global_dir=tmp, environ={...})` and `inference.load_endpoints()`; asserts four endpoints, `default == "host-local"`, `ALONG_TEST_ENDPOINT=docker-local` switches the default, `ALONG_TEST_CLOUD_API_KEY` resolves into `api_key`, the migration reports no change (final syntax), `hostconfig.check_secrets` passes, and `git check-ignore tests/along-home/.env` succeeds while `.env.example` is not ignored. No network.

### Step 2: Test helper and live-test wiring (REQ-2, REQ-3 host side)
- **Files**: `tests/support/along_home.py` (new), `tests/support/local_inference.py`, `tests/conformance/acp_probe.py`.
- `tests/support/along_home.py`:
  - `TEST_ALONG_HOME = <repo>/tests/along-home`; `source_dir()` returns `ALONG_TEST_HOME_SRC` or `TEST_ALONG_HOME`.
  - `use_test_along_home()` (context manager): creates `<ALONG_TEST_RUN_ROOT>/live-home-XXXX`, calls `alongkit.testenv.seed_home(home, source_dir())`, patches `ALONG_HOME` to it, clears `hostconfig` caches, restores on exit. This is only for callers that are not a `unittest.TestCase` (`acp_probe`, `require_local_inference`). Test cases use the Order 10 helper `hermetic.along_home(self, seed_from=TEST_ALONG_HOME)` instead; no second per-test home helper is written here.
  - `docker_run_args(endpoint)`: returns `["--add-host=host.docker.internal:host-gateway", "-v", "<src>/config.yaml:/home/along/.along/config.yaml:ro", ("--env-file", "<src>/.env" when present), "-e", "ALONG_TEST_ENDPOINT=docker-local", "-e", "ALONG_EXTRA_EGRESS=<host>:<port>"]` with host/port from `endpoint.base_url`. This is the standard layout shared with `along env` and VPS (debt--docker-config-and-env-file): config by read-only bind mount, variable values by `--env-file` into the process environment (the `.env` file itself is never mounted), state in the container's own volume.
- `require_local_inference()` calls `use_test_along_home()` before `inference.resolve()`, so `ALONG_LIVE_INFERENCE=1` runs read the test config, never the personal one. The default skip path (no `ALONG_LIVE_INFERENCE=1`) stays first and touches nothing.
- `acp_probe.py`: add `--along-home <dir>` to `run`; when set, copy `config.yaml` / `.env` into a temp dir, pass it as `ALONG_HOME` to the resolver (`hostconfig.load_host_config(global_dir=...)`) and to the child env, and remove the temp dir in the existing `finally`. Without the flag, behavior is unchanged (Q4 default).

### Step 3: Firewall `host:port` egress and `extra_hosts` (REQ-4)
- **Files**: `docker/init-firewall.sh`, `docker/entrypoint.sh`, `scripts/alongkit/environment.py`, `tests/test_docker_scripts.py`, `tests/test_along_env.py`.
- `init-firewall.sh`: accept `HOSTPORT_RE='^[A-Za-z0-9.-]+:[0-9]{1,5}$'` and `CIDRPORT_RE` in the allow file; split such entries into `PORT_ALLOWS` (ip, port) after `getent ahostsv4`; validate `1 <= port <= 65535`; create `ipset along-allow-port hash:net,port` in both the initial and the `--refresh` path (same tmp + `ipset swap` pattern as `along-allow`); add `iptables -A OUTPUT -p tcp -m set --match-set along-allow-port dst,dst -j ACCEPT` before the final `REJECT`. Bare hosts keep the 80/443 rule. Any parse error still goes through `lockdown` (fail closed).
- `entrypoint.sh`: no new variable; `ALONG_EXTRA_EGRESS` entries are copied as-is, so `host:port` reaches the allow file.
- `environment.py`: `validate_egress_host()` accepts the two `:port` forms; `load_env_config()` / `save_env_config()` / `generate_compose_yaml()` gain optional `extra_hosts` (list of `name:host-gateway` or `name:IPv4`, validated) emitted as compose `extra_hosts`.
- Tests (hermetic, no Docker): extend `TestDockerScriptsStructural` / `TestDockerScriptsHarness` in `tests/test_docker_scripts.py` (the harness already runs the scripts with stubbed `iptables` / `ipset`) to assert the port ipset rule, rejection of `host:99999` and `host:abc`, and that bare hosts still map to `--dports 80,443`; extend `tests/test_along_env.py` `test_egress_host_validation` and `test_generate_compose_yaml_deterministic` for `host:port` and `extra_hosts`.

### Step 4: Docker integration run with the test home (REQ-3, REQ-4)
- **Files**: `tests/test_docker_image_integration.py`.
- New opt-in class (same `ALONG_DOCKER_TESTS=1` gate plus `ALONG_LIVE_INFERENCE=1`): start the image with `docker_run_args(endpoint)` (no `ALONG_FIREWALL=off`), then inside the container run `along inference show --json` and `curl -sf <base_url><health_path>`; assert the endpoint is `docker-local`, the health call passes through the firewall, `example.com` is still blocked, and `git status --porcelain tests/along-home` on the host is empty after teardown.
- The ACP probe inside the container is not part of this step: it needs the image fixes of bug--linux-container-acp-hook-gaps (Order 17), which reuses this plumbing for its own verification.

### Step 5: Docs
- **Files**: `docs/topic--local-inference.md`, `docs/topic--autonomous-environment.md`.
- Local inference: "Test configuration" section (what `tests/along-home/` is, why it is separate from `~/.along/config.yaml`, `.env.example`, `ALONG_TEST_HOME_SRC`, `ALONG_TEST_ENDPOINT`, `acp_probe.py --along-home`).
- Autonomous environment: `host:port` egress entries, `extra_hosts`, `host.docker.internal` on Linux. Run `along kb-sync` after the edit.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_along_home_config.py tests/test_docker_scripts.py tests/test_along_env.py tests/test_inference_integration.py -q`
- Default run stays hermetic: `python .along/scripts/test.py -q` with no `tests/along-home/.env` present and no network (the new live classes skip).
- Manual opt-in on the maintainer machine: `ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_inference_integration.py -q` with a llama.cpp server on `:8080`; then `ALONG_DOCKER_TESTS=1 ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_docker_image_integration.py -q`; then `git status --porcelain tests/along-home` must be empty.
- `along lint`, `along sanitize`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 tracked `config.yaml` (Compose `${VAR}`, `api_key: "${VAR}"`) + `.env.example`, `.env` ignored | 1 |
| REQ-2 live, Docker and probe runs load `tests/along-home/`; default run hermetic | 2, 4 |
| REQ-3 no runtime side effects in `tests/along-home/` (ro mounts in Docker, temp copy on host) | 2, 4 |
| REQ-4 `host.docker.internal:host-gateway` and endpoint port through the firewall without disabling it | 3, 4 |

## Risks & Edge Cases
- **Read-only mount vs host migration**: if a future migration step wants to rewrite the test config, a `:ro` mount makes `load_host_config(migrate=True)` fail inside the container. Step 1 pins "migration is a no-op on `tests/along-home/config.yaml`" as a test, so any such change fails in the default run first.
- **`hash:net,port` availability**: needs the `ipset` kernel module type; Ubuntu 24.04 ships it. If the type is missing the script fails closed through `lockdown`, which the opt-in Docker test would show.
- **Port wider than intended**: `host:port` opens one TCP port to the resolved IPs of one name; `host.docker.internal` resolves to the gateway only. Documented as the narrow alternative to `ALONG_FIREWALL=off`.
- **Order 9 helper**: Decision 5 uses the API from the Order 9 plan; Step 2 is the only place that calls it, so a rename there is a one-line change here.
- **Developers with a personal `ALONG_HOME`**: inside test processes Order 9 replaces it with a temp dir; `ALONG_TEST_HOME_SRC` is the documented override.

## Open questions for the operator
- **Q1 Firewall**: explicit `host:port` entries in `ALONG_EXTRA_EGRESS` / `egress_allowlist`, derived by the Python helper from the selected endpoint. Default: yes (no shell parsing of YAML, no `ALONG_FIREWALL=off` for live tests).
- **Q2 Writable state on host runs**: copy `config.yaml` + `.env` (via Order 9 `testenv.seed_home()`) into a nested temp `ALONG_HOME` under the test run root, only for opt-in live tests. Default: copy; no `config_dir` / `state_dir` split.
- **Q3 Endpoints**: four named endpoints (`host-local`, `docker-local`, `container-local`, `cloud-test`) with `${VAR:-default}` URLs and `inference.default: "${ALONG_TEST_ENDPOINT:-host-local}"`. Default: yes.
- **Q4 Probe precedence**: `acp_probe.py --along-home <dir>`; tests pass `tests/along-home/`, manual runs keep the process host config. Override for tests is `ALONG_TEST_HOME_SRC` because Order 9 owns `ALONG_HOME` in test processes. Default: yes.
