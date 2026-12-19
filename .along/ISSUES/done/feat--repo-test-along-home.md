---
protocol: along
protocol_version: "4.9.1"
slug: repo-test-along-home
type: feat
status: done
completed: 2026-12-19
priority: high
created: 2026-12-17
updated: 2026-12-19
agent: antigravity
tags: [inference, docker, tests, config]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [debt--compose-style-env-references, debt--unified-repo-config-yaml, bug--test-runs-pollute-global-diagnostics, debt--test-temp-dir-leak]
related: [feat--harness-config-only-routing, bug--linux-container-acp-hook-gaps, bug--test-runs-pollute-global-diagnostics, debt--test-temp-dir-leak, spike--acp-runtime-hook-parity]
plan_status: approved
---

# Add repo-tracked tests/along-home config and Docker host-port plumbing

## Problem

Docker integration tests and Linux ACP conformance probes have no single repo-tracked test host-home configuration. Developers keep personal/workstation settings in `~/.along/config.yaml`, which is outside Git and unsuitable for silent projection into Docker (different test models/cloud endpoints, personal `.env` secrets, Windows `ensure` commands, and host loopback URLs). Inside containers, `docker/init-firewall.sh` also restricts outbound TCP to ports `80,443` (`--dports 80,443`), blocking host inference ports such as `:8080`, and Linux Docker lacks `host.docker.internal` unless `--add-host=host.docker.internal:host-gateway` is passed.

Design decision reached during discussion (`2026-12-17`): keep personal `~/.along/config.yaml` strictly separate from test configuration (do not copy/slice personal host config). Put a single dedicated test home under `tests/along-home/` (`config.yaml` + `.env.example` tracked in Git; `.env` excluded by `.gitignore`), using Compose `${VAR:-default}` syntax (`debt--compose-style-env-references`). Different test topologies use explicit named endpoints (`host-local`, `docker-local`, `container-local`, `cloud-test`) rather than magical `localhost` rewriting or synthetic Docker-resolve config flags.

## Requirements
- REQ-1: Provide `tests/along-home/` containing a Git-tracked `config.yaml` using Docker Compose `${VAR:-default}` syntax and `api_key: ${VAR}` (per `debt--compose-style-env-references`) plus a tracked `.env.example`, while `tests/along-home/.env` stays excluded by `.gitignore`.
- REQ-2: Opt-in live inference tests, Docker integration tests, and ACP probes MUST load configuration from `tests/along-home/` (unless `ALONG_HOME` is explicitly overridden), while default offline `python .along/scripts/test.py` runs MUST remain hermetic with no `.env` or live server needed.
- REQ-3: Test and Docker runners MUST keep `tests/along-home/` free of runtime side effects (`diagnostics/`, `.session/`, `.daemon/`, `envs/`) by mounting only `config.yaml:ro` into writable `/home/along/.along/` in containers and passing the optional `.env` with `--env-file` (operator decision 2026-12-18: the `.env` file is never mounted) (and isolating writable runtime state on host runs).
- REQ-4: Docker test container startup and `docker/init-firewall.sh` MUST support `--add-host=host.docker.internal:host-gateway` and permit the configured test inference endpoint host/port (beyond `80,443`) when bridging host-side or container/cloud test endpoints without turning off firewall protection globally.

## Open Questions (For Maintainer Review Before Planning)
- **Q1 (Firewall port allowance in Docker tests)**: Should Docker tests extract endpoint host/port dynamically from the active `config.yaml` into `ALONG_EXTRA_EGRESS` / firewall rules, use an explicit `ALONG_EXTRA_EGRESS_PORTS` env var in `docker/init-firewall.sh`, or accept `ALONG_FIREWALL=off` when non-firewall tests run against host LLM servers?
- **Q2 (Writable state separation on host live runs)**: On host runs (`ALONG_LIVE_INFERENCE=1` or `acp_probe.py --inference`), should test helpers copy `tests/along-home/{config.yaml,.env}` into a temporary `ALONG_HOME`, or split `config_dir` from writable `state_dir`/`diagnostics` so tracked `tests/along-home/` never gets dirty `git status`?
- **Q3 (Named endpoints vs env-parameterized URLs)**: Should `tests/along-home/config.yaml` declare separate named endpoints (`host-local` at `${ALONG_HOST_URL:-http://127.0.0.1:8080}`, `docker-local` at `${ALONG_DOCKER_URL:-http://host.docker.internal:8080}`, `container-local`, `cloud-test`), or one default overridable endpoint?
- **Q4 (`acp_probe.py` precedence)**: Should `acp_probe.py --inference` default to `tests/along-home/` when invoked from test scripts only, keeping developer CLI invocations on `~/.along/config.yaml` unless `ALONG_HOME` / `--along-home` is specified?

Proposed defaults (2026-12-17, see `plan.md`): Q1 explicit `host:port` egress entries derived by the test helper; Q2 copy into a nested temp `ALONG_HOME` under the Order 9 run root (`testenv.seed_home()`), opt-in tests only; Q3 four named endpoints with `${VAR:-default}` URLs; Q4 `acp_probe.py --along-home`, test override `ALONG_TEST_HOME_SRC`.

## Acceptance Criteria
- [x] `tests/along-home/config.yaml` and `tests/along-home/.env.example` exist in Git and load via `hostconfig` / `inference` with `${VAR}` interpolation from `tests/along-home/.env` (using bare `api_key: "${ALONG_TEST_CLOUD_API_KEY}"` so `envcfg.extract_single_env_var` preserves the var name).
- [x] Default `python .along/scripts/test.py -q` passes hermetically without `tests/along-home/.env` or network access (targeted run verified; full suite runs in `wrap`).
- [x] Docker test plumbing mounts `config.yaml:ro` into `/home/along/.along/` (+ `--env-file tests/along-home/.env` when present), opens configured endpoint port through `along-allow-port` firewall ipset, and leaves `git status` clean inside `tests/along-home/` (opt-in `TestDockerTestAlongHome` skips cleanly without `ALONG_DOCKER_TESTS=1` / `ALONG_LIVE_INFERENCE=1`; `TestDockerScriptsHarness` skips on Windows without Git Bash).
- [x] `along lint`, `along sanitize`, and automated unit/integration tests pass.
