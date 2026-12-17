---
protocol: along
protocol_version: "4.9.1"
slug: repo-test-along-home
type: feat
status: open
priority: high
created: 2026-12-17
updated: 2026-12-17
agent: antigravity
tags: [inference, docker, tests, config]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [debt--compose-style-env-references]
related: [feat--harness-config-only-routing, bug--linux-container-acp-hook-gaps, spike--acp-runtime-hook-parity]
---

# Add repo-tracked tests/along-home config and Docker host-port plumbing

## Problem

Docker integration tests and Linux ACP conformance probes have no single repo-tracked test host-home configuration. Developers keep machine-specific settings in `~/.along/config.yaml`, which is outside Git and unsuitable for automated Docker mounts (mixing personal secrets/sessions, Windows `ensure` commands, and loopback URLs). Inside containers, `docker/init-firewall.sh` also restricts outbound TCP to ports `80,443`, blocking host inference ports such as `:8080`.

## Requirements
- REQ-1: Provide `tests/along-home/` containing a Git-tracked `config.yaml` using Docker Compose `${VAR:-default}` syntax and `api_key: ${VAR}` (per `debt--compose-style-env-references`) plus a tracked `.env.example`, while `tests/along-home/.env` stays excluded by `.gitignore`.
- REQ-2: Opt-in live inference tests, Docker integration tests, and ACP probes MUST load configuration from `tests/along-home/` (unless `ALONG_HOME` is explicitly overridden), while default offline `python .along/scripts/test.py` runs MUST remain hermetic with no `.env` or live server needed.
- REQ-3: Test and Docker runners MUST keep `tests/along-home/` free of runtime side effects (`diagnostics/`, `.session/`, `.daemon/`, `envs/`) by mounting only `config.yaml:ro` and optional `.env:ro` into writable `/home/along/.along/` in containers (and isolating writable runtime state on host runs).
- REQ-4: Docker test container startup and `docker/init-firewall.sh` MUST support `--add-host=host.docker.internal:host-gateway` and permit the configured test inference endpoint host/port (beyond `80,443`) when bridging host-side or container/cloud test endpoints without turning off firewall protection globally.

## Acceptance Criteria
- [ ] `tests/along-home/config.yaml` and `tests/along-home/.env.example` exist in Git and load via `hostconfig` / `inference` with `${VAR}` interpolation from `tests/along-home/.env`.
- [ ] Default `python .along/scripts/test.py -q` passes hermetically without `tests/along-home/.env` or network access.
- [ ] Docker test run mounts `config.yaml:ro` (+ `.env:ro` when present) into `/home/along/.along/`, connects to configured endpoint port through firewall, and leaves `git status` clean inside `tests/along-home/`.
- [ ] `along lint`, `along sanitize`, and automated unit/integration tests pass.
