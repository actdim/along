---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: repo-test-along-home
agent: antigravity
branch: main
commit: 873e4d61
summary: Add repo-tracked tests/along-home config, isolated test/probe helpers, firewall host:port egress with along-allow-port ipset, compose extra_hosts validation, opt-in Docker test class, and docs
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [feat--repo-test-along-home]
decisions: []
files: [.along/ISSUES/feat--repo-test-along-home.md, .along/ISSUES/feat--repo-test-along-home/plan.md, docker/init-firewall.sh, docs/topic--autonomous-environment.md, docs/topic--local-inference.md, scripts/alongkit/environment.py, tests/along-home/.env.example, tests/along-home/config.yaml, tests/conformance/acp_probe.py, tests/support/along_home.py, tests/support/local_inference.py, tests/test_along_env.py, tests/test_along_home_config.py, tests/test_docker_image_integration.py, tests/test_docker_scripts.py, tests/test_inference_integration.py]
---

# Session: Repo test along home

## Summary
Add repo-tracked tests/along-home config, isolated test/probe helpers, firewall host:port egress with along-allow-port ipset, compose extra_hosts validation, opt-in Docker test class, and docs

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
| 5 | Step 5 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: repo-test-along-home
- 2026-12-19T01:54:41Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-19T01:56:39Z edit .along/ISSUES/feat--repo-test-along-home/plan.md
- 2026-12-19T01:56:58Z step 1: pending -> in-progress
- 2026-12-19T01:57:08Z edit tests/along-home/config.yaml
- 2026-12-19T01:57:10Z edit tests/along-home/.env.example
- 2026-12-19T01:57:11Z edit tests/test_along_home_config.py
- 2026-12-19T01:57:21Z step 1: in-progress -> passed
- 2026-12-19T01:57:25Z step 2: pending -> in-progress
- 2026-12-19T01:57:49Z edit tests/support/along_home.py
- 2026-12-19T01:57:50Z edit tests/support/local_inference.py
- 2026-12-19T01:57:51Z edit tests/conformance/acp_probe.py
- 2026-12-19T01:57:53Z edit tests/test_inference_integration.py
- 2026-12-19T01:58:07Z edit tests/test_along_home_config.py (x2)
- 2026-12-19T01:58:17Z step 2: in-progress -> passed
- 2026-12-19T01:58:23Z step 3: pending -> in-progress
- 2026-12-19T01:58:50Z edit docker/init-firewall.sh
- 2026-12-19T01:58:51Z edit scripts/alongkit/environment.py
- 2026-12-19T01:58:52Z edit tests/test_docker_scripts.py
- 2026-12-19T01:58:53Z edit tests/test_along_env.py
- 2026-12-19T01:59:22Z step 3: in-progress -> passed
- 2026-12-19T01:59:27Z step 4: pending -> in-progress
- 2026-12-19T01:59:39Z edit tests/test_docker_image_integration.py
- 2026-12-19T01:59:52Z step 4: in-progress -> passed
- 2026-12-19T01:59:56Z step 5: pending -> in-progress
- 2026-12-19T02:00:06Z edit docs/topic--local-inference.md
- 2026-12-19T02:00:07Z edit docs/topic--autonomous-environment.md
- 2026-12-19T02:00:27Z step 5: in-progress -> passed
- 2026-12-19T02:01:04Z edit .along/ISSUES/feat--repo-test-along-home.md
- 2026-12-19T02:01:05Z edit .along/ISSUES/feat--repo-test-along-home/plan.md
- 2026-12-19T02:05:03Z test FAIL (Wrap Quality Gate)
- 2026-12-19T02:09:24Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: Test home files and loader test

VERDICT: PASS

##### Files Added
- `tests/along-home/config.yaml`
- `tests/along-home/.env.example`
- `tests/test_along_home_config.py`

##### Checks
- `tests/along-home/config.yaml` defines `host-local`, `docker-local`, `container-local`, and `cloud-test` using Compose `${VAR:-default}` syntax, integer literal `context: 131072`, and bare `api_key: "${ALONG_TEST_CLOUD_API_KEY}"` (matching `config/along-host-config.example.yaml` and preserving `envcfg.extract_single_env_var` behavior for `resolve_endpoint_key`).
- `tests/along-home/.env.example` declares all 7 referenced variables with empty defaults.
- `tests/test_along_home_config.py` copies into `hermetic.temp_dir(self, "along-home")` (never points `global_dir` at `tests/along-home/`), avoids `shutil.rmtree(..., ignore_errors=True)`, and verifies defaults, env overrides, dotenv key resolution, no-op migration, secret guard, `.gitignore` behavior, and `.env.example` coverage.
- Test result: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_along_home_config.py -q` -> Ran 8 tests in 0.122s, OK.

### Review step-2

#### Step 2 Review: Test helper and live-test wiring

VERDICT: PASS

##### Files Changed
- `tests/support/along_home.py` (new)
- `tests/support/local_inference.py`
- `tests/conformance/acp_probe.py`
- `tests/test_inference_integration.py` (1-line update: `ALONG_HOME` -> `ALONG_TEST_HOME_SRC` per Decision 4 / revised `plan.md`)
- `tests/test_along_home_config.py` (added `TestAlongHomeHelpers`)

##### Checks
- `use_test_along_home()` seeds a nested `<ALONG_TEST_RUN_ROOT>/live-home-XXXX` copy via `testenv.seed_home`, patches `ALONG_HOME`, clears hostconfig cache, and restores on exit (falling back to a self-cleaned temp dir when run root is unset).
- `docker_run_args(endpoint)` passes `--add-host=host.docker.internal:host-gateway`, bind-mounts only `config.yaml:ro`, passes optional `.env` strictly via `--env-file` (never `-v`), and sets `ALONG_TEST_ENDPOINT=docker-local` and `ALONG_EXTRA_EGRESS=<host>:<port>`.
- `require_local_inference()` preserves the immediate `ALONG_LIVE_INFERENCE=1` skip check before entering `use_test_along_home()`.
- `acp_probe.py` adds `--along-home` on `run` and `along_home` keyword on `run_probe()` / `_prepare_probe_inference()`, copying into `along-acp-home-*`, passing `global_dir` to `resolve`/`ensure`/`runtime_launch`, setting child `ALONG_HOME`, and cleaning up via `along_testenv.rmtree_robust` without touching Codex home handling (`_codex_acp_config_toml`).
- Tests: `test_along_home_config.py` (14 OK), `test_inference_integration.py` + `test_acp_probe_logger.py` (28 run, 1 live skipped, OK).

### Review step-3

#### Step 3 Review: Firewall host:port egress and extra_hosts

VERDICT: PASS

##### Files Changed
- `docker/init-firewall.sh` (LF preserved)
- `scripts/alongkit/environment.py`
- `tests/test_docker_scripts.py`
- `tests/test_along_env.py`

(`docker/entrypoint.sh` inspected and left unchanged: lines 21-29 copy `ALONG_EXTRA_EGRESS` entries verbatim without filtering `:`.)

##### Checks
- `docker/init-firewall.sh` validates `HOSTPORT_RE` / `CIDRPORT_RE` with `10#` base-10 port range `1..65535`, calls `lockdown` before `exit 1` on invalid host/port entries, resolves host:port entries into `PORT_ALLOWS` (`<ip>,tcp:<port>` or `<cidr>,tcp:<port>`), maintains `along-allow-port` (`hash:net,port`) in both initial and `--refresh` tmp+swap paths using `${PORT_ALLOWS[@]+"${PORT_ALLOWS[@]}"}` for `set -u` safety, and adds `iptables -A OUTPUT -p tcp -m set --match-set along-allow-port dst,dst -j ACCEPT` before the final `REJECT` while keeping the bare-host `--dports 80,443` rule unchanged.
- `scripts/alongkit/environment.py` extends `validate_egress_host()` for `host:port` / `CIDR:port` (1..65535), adds `validate_extra_host()` (`name:host-gateway` or `name:IPv4` with octet bounds 0..255), and supports optional `extra_hosts` in `load_env_config()`, `save_env_config()` (omitted when empty to keep `env.yaml` < 20 lines), and `generate_compose_yaml()`.
- Tests: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docker_scripts.py tests/test_along_env.py -q` -> Ran 43 tests in 4.185s, OK (skipped=5).
- Note on skipped tests: the 5 `TestDockerScriptsHarness` tests skipped on this Windows host because no functional bash binary is installed (`which bash` resolves to the WindowsApps stub; Git Bash is absent). The bash harness assertions were manually verified against `docker/init-firewall.sh` and will execute on Linux/CI.

### Review step-4

#### Step 4 Review: Docker integration run with the test home

VERDICT: PASS

##### Files Changed
- `tests/test_docker_image_integration.py`

##### Checks
- Added `TestDockerTestAlongHome` gated behind BOTH `ALONG_DOCKER_TESTS=1` and `ALONG_LIVE_INFERENCE=1` (plus `docker` on `PATH`), reusing `TestDockerImageIntegration.image_tag`, calling `along_home.docker_run_args(cls.endpoint)` without `ALONG_FIREWALL=off`.
- Added methods `test_endpoint_is_docker_local`, `test_endpoint_health_through_firewall`, `test_unlisted_host_still_blocked`, and `test_test_home_clean_after_teardown`.
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docker_image_integration.py -q` -> Ran 13 tests in 0.000s, OK (skipped=13).
- `git status --porcelain -u tests/along-home` shows only `tests/along-home/.env.example` and `tests/along-home/config.yaml`.
- Note: live Docker verification requires maintainer host flags `ALONG_DOCKER_TESTS=1 ALONG_LIVE_INFERENCE=1` with a running llama.cpp endpoint on `:8080`.

### Review step-5

#### Step 5 Review: Docs and KB sync

VERDICT: PASS

##### Files Changed
- `docs/topic--local-inference.md`
- `docs/topic--autonomous-environment.md`

##### Checks
- `docs/topic--local-inference.md`: added Section 6 (`Test Configuration (tests/along-home/)`) covering separation from `~/.along/config.yaml`, four named endpoints, `.env.example`, `ALONG_TEST_HOME_SRC`, `ALONG_TEST_ENDPOINT`, `use_test_along_home()`, `docker_run_args()` (`config.yaml:ro` + `--env-file`), and `acp_probe.py --along-home`; updated `sources:` and `updated: 2026-12-19`.
- `docs/topic--autonomous-environment.md`: documented bare host/CIDR (`along-allow`, 80/443), `host:port`/`CIDR:port` (`along-allow-port`, `hash:net,port`, tmp+swap refresh, fail-closed `lockdown`), `extra_hosts` in `env.yaml` / `compose.yaml`, and `host.docker.internal:host-gateway` on Linux; updated `updated: 2026-12-19`.
- `python scripts/along_kb_sync.py` and `python scripts/along_kb_sync.py --check` passed (864 root links + 39 subproject links verified, taxonomy and doc-routing gates clean).
