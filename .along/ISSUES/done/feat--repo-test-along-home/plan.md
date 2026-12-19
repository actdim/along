# Plan: Repo-tracked `tests/along-home/` test config and Docker host-port plumbing

Execution Mode: Role-Based
Order: 16
Depends on: debt--compose-style-env-references (Order 7, `${VAR}` interpolation and plain `api_key`), debt--unified-repo-config-yaml (Order 8, shared `yamlcfg` engine under `hostconfig`), bug--test-runs-pollute-global-diagnostics (Order 9, `testenv.start_run` / `seed_home`), debt--test-temp-dir-leak (Order 10, `hermetic.along_home` per-test helper)
Touches: `tests/along-home/config.yaml` (new), `tests/along-home/.env.example` (new), `tests/support/along_home.py` (new), `tests/support/local_inference.py`, `tests/conformance/acp_probe.py`, `docker/init-firewall.sh`, `docker/entrypoint.sh`, `scripts/alongkit/environment.py`, `tests/test_docker_scripts.py`, `tests/test_along_env.py`, `tests/test_docker_image_integration.py`, `tests/test_along_home_config.py` (new), `docs/topic--local-inference.md`, `docs/topic--autonomous-environment.md`

## Problem & Root Cause (verified in code)

- There is no test host config in the repository. Live tests resolve endpoints from the operator's own host config: `tests/support/local_inference.py` `require_local_inference()` (line 19) calls `inference.resolve(endpoint_name)` with no `global_dir`, so `hostconfig.load_host_config()` reads `~/.along/config.yaml` (or whatever `ALONG_HOME` points at). The ACP probe does the same: `tests/conformance/acp_probe.py` `_prepare_probe_inference()` (line 601) calls `along_inference.resolve(ep_name)` and `ensure(ep)` against the personal host config.
- Docker has no way to receive a test config: `scripts/alongkit/environment.py` `generate_compose_yaml()` (line 265) mounts only `repo`, `claude_auth`, `opencode_auth`, `cache` volumes; nothing reaches `/home/along/.along/config.yaml`. `tests/test_docker_image_integration.py` (line 68) starts the image with `docker run -d ... -e ALONG_EXTRA_EGRESS=example.org` and no `--add-host`.
- The firewall only opens ports 80 and 443: `docker/init-firewall.sh` adds one rule `-m set --match-set along-allow dst -m multiport --dports 80,443 -j ACCEPT`. Host names and CIDRs from `--allow-file` are validated by `HOST_RE='^[A-Za-z0-9.-]+$'` / `CIDR_RE`, so an entry such as `host.docker.internal:8080` is rejected today. `docker/entrypoint.sh` builds the allow file from the comma list `ALONG_EXTRA_EGRESS`. `environment.validate_egress_host()` (line 75) applies the same `HOST_RE` / `CIDR_RE` on the Python side.
- `.gitignore` already ignores `.env` and `*.env` at any depth, so `tests/along-home/.env` is ignored without a new rule, while `.env.example` is not matched (it does not end in `.env`). No ignore change is needed; a test will pin this.
- Writable runtime state: `hostconfig.load_host_config(migrate=True)` (line 1072) may write the config and `.env` during migration, and diagnostics / session code writes under `ALONG_HOME`. Pointing `ALONG_HOME` straight at `tests/along-home/` would dirty the tracked folder.

## Design / Decisions

1. **The test home (REQ-1)**: `tests/along-home/config.yaml` is a complete host config in final Order-7 syntax (Compose `${VAR}` / `${VAR:-default}`, plain `api_key: "${VAR}"`, no `${env:` and no `api_key_env`), so the host migration is a no-op on it and a read-only mount never needs a write. It is a separate config for tests; it never copies, slices or reads the operator's `~/.along/config.yaml`. `tests/along-home/.env.example` lists every variable the config references with safe empty or local defaults. `tests/along-home/.env` stays git-ignored. Operator rule (2026-12-18): every config level is one `config.yaml` + `.env` pair (host `~/.along/`, repo `.along/config.yaml` + git-ignored `.along/.env`, tests `tests/along-home/`, `along env` folder); root `<repo>/.env` is never read by Along. This plan only creates the test pair; the repo `.along/.env` level belongs to debt--unified-repo-config-yaml (Order 8).
2. **Named endpoints (Q3 default)**: explicit named endpoints, each with an overridable URL, instead of one endpoint with URL rewriting:
   - `host-local`: `base_url: "${ALONG_TEST_HOST_URL:-http://127.0.0.1:8080}"` (tests on the host against a llama.cpp server on the host).
   - `docker-local`: `base_url: "${ALONG_TEST_DOCKER_URL:-http://host.docker.internal:8080}"` (tests inside the container against the host server).
   - `container-local`: `base_url: "${ALONG_TEST_CONTAINER_URL:-http://127.0.0.1:8080}"` (server running inside the container).
   - `cloud-test`: `base_url: "${ALONG_TEST_CLOUD_URL:-https://api.deepseek.com}"`, `api_key: "${ALONG_TEST_CLOUD_API_KEY}"` (bare single-var ref without `:-` so `envcfg.extract_single_env_var()` returns `ALONG_TEST_CLOUD_API_KEY` per `config/along-host-config.example.yaml` and `docs/topic--local-inference.md`; unset still resolves to `""`). Only loaded and validated here; live cloud runs belong to feat--harness-config-only-routing (Order 19), which also owns health semantics for cloud endpoints.
   - `inference.default: "${ALONG_TEST_ENDPOINT:-host-local}"`; Docker runs set `ALONG_TEST_ENDPOINT=docker-local`.
   - `context` stays a YAML integer literal (`131072`), because an interpolated value is a string and `_validate_inference_endpoint()` (hostconfig.py line 529) requires an int. `model: "${ALONG_TEST_MODEL:-local}"`, `apis: [openai-chat, openai-responses, anthropic-messages]`, no `ensure` (the server is started by the developer; tests skip when it is down).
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
- Class `TestRepoTestAlongHome(unittest.TestCase)`; fixture: `tmp = hermetic.temp_dir(self, "along-home")` (Order 10 helper in `tests/hermetic.py`), `shutil.copy` of `config.yaml` and `.env.example` (as `.env` only in the test that needs values), `hostconfig.clear_cache()` in `setUp` / `addCleanup`. Never point `global_dir` at `tests/along-home/` itself. Test names and assertions:
  - `test_endpoints_load_with_defaults`: `set(load_endpoints(...))` == `{"host-local", "docker-local", "container-local", "cloud-test"}`; `host-local.base_url == "http://127.0.0.1:8080"`; `docker-local.base_url == "http://host.docker.internal:8080"`; `context == 131072` and is `int`.
  - `test_default_endpoint_switches_by_env`: with `environ={}` the default is `host-local`; with `environ={"ALONG_TEST_ENDPOINT": "docker-local"}` it is `docker-local`.
  - `test_url_override_by_env`: `ALONG_TEST_HOST_URL=http://10.0.0.5:9000` changes `host-local.base_url` to that value.
  - `test_cloud_key_from_dotenv`: temp `.env` with `ALONG_TEST_CLOUD_API_KEY=sk-test-123`; `resolve_endpoint_key(cloud-test, env_map)` returns `("sk-test-123", "ALONG_TEST_CLOUD_API_KEY", True)` (Order 7 return shape).
  - `test_final_syntax_no_migration`: file text has no `${env:` and no `api_key_env`; loading with `migrate=True` leaves the temp copy byte-identical (compare bytes before/after).
  - `test_no_literal_secrets`: `hostconfig.check_secrets(<parsed yaml>) == []`.
  - `test_dotenv_ignored_example_tracked`: `git check-ignore -q tests/along-home/.env` exit 0; `git check-ignore -q tests/along-home/.env.example` exit 1 (run with `cwd=REPO_ROOT`, read-only git call).
  - `test_example_lists_every_referenced_var`: every `${NAME...}` name in `config.yaml` (regex `\$\{([A-Z0-9_]+)`) appears as `NAME=` in `.env.example`.

### Step 2: Test helper and live-test wiring (REQ-2, REQ-3 host side)
- **Files**: `tests/support/along_home.py` (new), `tests/support/local_inference.py`, `tests/conformance/acp_probe.py`.
- `tests/support/along_home.py`:
  - `TEST_ALONG_HOME = <repo>/tests/along-home`; `source_dir()` returns `ALONG_TEST_HOME_SRC` or `TEST_ALONG_HOME`.
  - `use_test_along_home()` (context manager): creates `<ALONG_TEST_RUN_ROOT>/live-home-XXXX`, calls `alongkit.testenv.seed_home(home, source_dir())`, patches `ALONG_HOME` to it, clears `hostconfig` caches, restores on exit. This is only for callers that are not a `unittest.TestCase` (`acp_probe`, `require_local_inference`). Test cases use the Order 10 helper `hermetic.along_home(self, seed_from=TEST_ALONG_HOME)` instead; no second per-test home helper is written here.
  - `docker_run_args(endpoint)`: returns `["--add-host=host.docker.internal:host-gateway", "-v", "<src>/config.yaml:/home/along/.along/config.yaml:ro", ("--env-file", "<src>/.env" when present), "-e", "ALONG_TEST_ENDPOINT=docker-local", "-e", "ALONG_EXTRA_EGRESS=<host>:<port>"]` with host/port from `endpoint.base_url`. This is the standard layout shared with `along env` and VPS (debt--docker-config-and-env-file): config by read-only bind mount, variable values by `--env-file` into the process environment (the `.env` file itself is never mounted), state in the container's own volume.
- `require_local_inference()` calls `use_test_along_home()` before `inference.resolve()`, so `ALONG_LIVE_INFERENCE=1` runs read the test config, never the personal one. The default skip path (no `ALONG_LIVE_INFERENCE=1`) stays first and touches nothing. Update `tests/test_inference_integration.py` `test_require_local_inference_skips_when_disabled_or_unconfigured` to pass `ALONG_TEST_HOME_SRC` instead of `ALONG_HOME` to match Decision 4.
- `acp_probe.py`: add `--along-home <dir>` to the `run` sub-parser (`_parse_args()` line 829, `p_run` at line 835, next to `--mode` at line 841) and a keyword `along_home: Optional[str] = None` to `run_probe()` (line 614); `_prepare_probe_inference()` (line 601) receives it. When set: copy `config.yaml` / `.env` into `tempfile.mkdtemp(prefix="along-acp-home-")`, call `hostconfig.clear_cache()`, resolve with `along_inference.resolve(ep_name, global_dir=<temp>)` (`resolve()` at inference.py line 191 already takes `global_dir`), set `ALONG_HOME=<temp>` in the child env, and remove the temp dir in the existing `finally` (line 719). Without the flag, behavior is unchanged (Q4 default).
- Tests (add to `tests/test_along_home_config.py`, hermetic):
  - `test_use_test_along_home_copies_and_restores`: with `ALONG_TEST_RUN_ROOT` patched to `hermetic.temp_dir(self)`, inside `use_test_along_home()` `os.environ["ALONG_HOME"]` is a dir under that root holding `config.yaml`; after exit `ALONG_HOME` equals its previous value; the source folder mtime/bytes are unchanged.
  - `test_source_dir_override`: `ALONG_TEST_HOME_SRC=<temp dir>` makes `source_dir()` return it.
  - `test_docker_run_args_layout`: for an endpoint with `base_url="http://host.docker.internal:8080"` the list contains `--add-host=host.docker.internal:host-gateway`, a `-v` value ending in `:/home/along/.along/config.yaml:ro`, `ALONG_EXTRA_EGRESS=host.docker.internal:8080`, `ALONG_TEST_ENDPOINT=docker-local`, `--env-file` only when the source `.env` exists, and never a `-v` for `.env`.
  - `test_require_local_inference_skips_without_opt_in`: without `ALONG_LIVE_INFERENCE=1` it raises `unittest.SkipTest` and `use_test_along_home` is not entered (patched mock not called).

### Step 3: Firewall `host:port` egress and `extra_hosts` (REQ-4)
- **Files**: `docker/init-firewall.sh`, `docker/entrypoint.sh`, `scripts/alongkit/environment.py`, `tests/test_docker_scripts.py`, `tests/test_along_env.py`.
- `init-firewall.sh`: accept `HOSTPORT_RE='^[A-Za-z0-9.-]+:[0-9]{1,5}$'` and `CIDRPORT_RE` in the allow file; split such entries into `PORT_ALLOWS` (ip, port) after `getent ahostsv4`; validate `1 <= port <= 65535`; create `ipset along-allow-port hash:net,port` in both the initial and the `--refresh` path (same tmp + `ipset swap` pattern as `along-allow`); add `iptables -A OUTPUT -p tcp -m set --match-set along-allow-port dst,dst -j ACCEPT` before the final `REJECT`. Bare hosts keep the 80/443 rule. Any parse error still goes through `lockdown` (fail closed).
- `entrypoint.sh`: no new variable; `ALONG_EXTRA_EGRESS` entries (split at line 22) are copied as-is, so `host:port` reaches the allow file. Edit only if the copy loop filters entries; otherwise leave the file unchanged.
- Current anchors in `init-firewall.sh`: `HOST_RE` line 75, validation line 79, `--refresh` branch line 38 with tmp sets at lines 112-113, initial sets lines 131-132, the 80/443 rule line 180, final `REJECT` line 186.
- `environment.py`: `validate_egress_host()` accepts the two `:port` forms; `load_env_config()` / `save_env_config()` / `generate_compose_yaml()` gain optional `extra_hosts` (list of `name:host-gateway` or `name:IPv4`, validated) emitted as compose `extra_hosts`.
- Tests (hermetic, no Docker): extend `TestDockerScriptsStructural` / `TestDockerScriptsHarness` in `tests/test_docker_scripts.py` (the harness already runs the scripts with stubbed `iptables` / `ipset`) to assert the port ipset rule, rejection of `host:99999` and `host:abc`, and that bare hosts still map to `--dports 80,443`; extend `tests/test_along_env.py` `test_egress_host_validation` (line 229) and `test_generate_compose_yaml_deterministic` (line 114) for `host:port` and `extra_hosts`.
- New test methods:
  - `TestDockerScriptsStructural.test_init_firewall_port_ipset_structural`: script text contains `along-allow-port`, `hash:net,port`, `--match-set along-allow-port dst,dst` and the `--dports 80,443` rule is still present.
  - `TestDockerScriptsHarness.test_init_firewall_host_port_entry` (uses the existing stub harness of `test_init_firewall_rules_and_lockdown`, line 279): allow file `host.docker.internal:8080` -> stub `ipset` log has `add along-allow-port <ip>,tcp:8080` (or `<ip>,8080`, whichever form the script emits; assert the exact emitted form) and the iptables log has the port-set rule before `REJECT`.
  - `TestDockerScriptsHarness.test_init_firewall_bad_port_locks_down`: entries `host:99999` and `host:abc` each end in the lockdown path (non-zero exit, lockdown marker in the stub log).
  - `TestEnvYamlSafety.test_egress_host_validation`: `validate_egress_host("host.docker.internal:8080")` and `("10.0.0.0/8:5432")` pass; `("h:0")`, `("h:65536")`, `("h:abc")` raise `ValueError`.
  - `TestEnvConfigAndCompose.test_generate_compose_yaml_extra_hosts`: config with `extra_hosts: ["host.docker.internal:host-gateway"]` emits that list under the runner service; invalid `"bad name:x"` raises `EnvConfigError` in `load_env_config`.

### Step 4: Docker integration run with the test home (REQ-3, REQ-4)
- **Files**: `tests/test_docker_image_integration.py`.
- New opt-in class `TestDockerTestAlongHome(unittest.TestCase)` (same `ALONG_DOCKER_TESTS=1` gate plus `ALONG_LIVE_INFERENCE=1`; reuses the image built by `TestDockerImageIntegration.setUpClass`, line 54, or builds the same tag; methods `test_endpoint_is_docker_local`, `test_endpoint_health_through_firewall`, `test_unlisted_host_still_blocked`, `test_test_home_clean_after_teardown`): start the image with `docker_run_args(endpoint)` (no `ALONG_FIREWALL=off`), then inside the container run `along inference show --json` and `curl -sf <base_url><health_path>`; assert the endpoint is `docker-local`, the health call passes through the firewall, `example.com` is still blocked, and `git status --porcelain tests/along-home` on the host is empty after teardown.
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

## Decisions taken
- **Q1 Firewall**: explicit `host:port` entries in `ALONG_EXTRA_EGRESS` / `egress_allowlist`, derived by the Python helper from the selected endpoint; no shell parsing of YAML, no `ALONG_FIREWALL=off` for live tests. (default, operator may override)
- **Q2 Writable state on host runs**: copy `config.yaml` + `.env` (via Order 9 `testenv.seed_home()`) into a nested temp `ALONG_HOME` under the test run root, only for opt-in live tests; no `config_dir` / `state_dir` split. (default, operator may override)
- **Q3 Endpoints**: four named endpoints (`host-local`, `docker-local`, `container-local`, `cloud-test`) with `${VAR:-default}` URLs and `inference.default: "${ALONG_TEST_ENDPOINT:-host-local}"`. (default, operator may override)
- **Q4 Probe precedence**: `acp_probe.py --along-home <dir>`; tests pass `tests/along-home/`, manual runs keep the process host config. Override for tests is `ALONG_TEST_HOME_SRC` because Order 9 owns `ALONG_HOME` in test processes. (default, operator may override)
- **`.env` reaches Docker by `--env-file`, never as a mount** (operator decision 2026-12-18, overrides the ticket's REQ-3 / acceptance wording "`.env:ro`"): `docker_run_args()` passes `--env-file <src>/.env`; only `config.yaml` is bind-mounted `:ro` at `/home/along/.along/config.yaml`; state stays in the container's volume.
- **Config levels** (operator decision 2026-12-18): one `config.yaml` + `.env` pair per level; this plan adds only the test level. It does not read root `<repo>/.env` and does not create `.along/.env`.

## Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_along_home_config.py -q` -> all pass, no network.
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docker_scripts.py tests/test_along_env.py -q` -> all pass (Docker not needed).
3. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference_integration.py tests/test_docker_image_integration.py -q` -> live / Docker classes report skipped without the opt-in variables, no failures.
4. `git status --porcelain tests/along-home` -> only the two new tracked files before commit, nothing after the test runs (no `diagnostics/`, `.session/`, `.env`).
5. Opt-in (maintainer machine only, not required for done): the two manual commands in the Verification Plan.
6. `along lint tests/along-home/config.yaml tests/along-home/.env.example docs/topic--local-inference.md docs/topic--autonomous-environment.md` -> clean.
7. `along sanitize` -> no findings on touched files.
8. `along kb-sync` after the docs edit (Step 5).

## Definition of done
- [x] AC1: `tests/along-home/config.yaml` and `.env.example` are tracked and load via `hostconfig` / `inference` with `${VAR}` values from a `.env` (tests `test_endpoints_load_with_defaults`, `test_cloud_key_from_dotenv`, `test_final_syntax_no_migration`).
- [x] AC2: default run is hermetic: commands 1-3 pass with no `tests/along-home/.env` and no network; live and Docker classes skip cleanly without opt-in env vars.
- [x] AC3: Docker helper mounts `config.yaml:ro` at `/home/along/.along/config.yaml`, passes `.env` by `--env-file` (operator override of "`.env:ro`"), configures `along-allow-port` for `host:port`, and leaves `tests/along-home` clean (`test_docker_run_args_layout`, `test_init_firewall_port_ipset_structural`, opt-in `TestDockerTestAlongHome` skipping cleanly without `ALONG_DOCKER_TESTS=1` / `ALONG_LIVE_INFERENCE=1`; `TestDockerScriptsHarness` skips on Windows without Git Bash).
- [x] AC4: `along lint`, `along sanitize` and the affected tests pass.
- [x] Every REQ in the Requirement -> Step map has its step merged.

## Do not
- Do not read, copy or slice the operator's `~/.along/config.yaml` or `~/.along/.env` anywhere (tests, helper, probe).
- Do not point `ALONG_HOME` or `global_dir` directly at `tests/along-home/`; always a temp copy.
- Do not commit `tests/along-home/.env`; do not add a `.gitignore` rule (the existing `.env` / `*.env` rules cover it).
- Do not add `ALONG_FIREWALL=off` to any test, and do not widen the bare-host rule beyond ports 80/443.
- Do not add a `config_dir` / `state_dir` split to `hostconfig`, and do not add new `.along/config.json` readers or repo config keys.
- Do not change `along env` file names, compose volumes or the `VOLUME` line (debt--docker-config-and-env-file, Order 17b) or the Dockerfile runtimes (bug--linux-container-acp-hook-gaps, Order 17).
- Do not touch Codex home handling in `acp_probe.py` (`_codex_acp_config_toml`, Order 18).
- Do not edit existing tests or fixtures to make them pass beyond the extensions named in Steps 2-4; do not hand-edit projections (`ISSUES.md`, `docs/INDEX.md`).
