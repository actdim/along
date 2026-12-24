---
protocol: along
protocol_version: "4.9.1"
slug: docker-config-and-env-file
type: debt
status: done
completed: 2026-12-20
priority: high
created: 2026-12-18
updated: 2026-12-20
agent: claude-code
tags: [docker, config, secrets, vps, environment]
blocked_by: [debt--unified-repo-config-yaml, feat--repo-test-along-home, bug--linux-container-acp-hook-gaps]
related: [debt--compose-style-env-references, feat--harness-config-only-routing, bug--codex-acp-headless-gaps]
plan_status: approved
---

# Docker and along env: one image, config.yaml mount, .env via env_file, no login volumes

## Problem
Operator rule (2026-12-18): every configuration level is one pair of files, `config.yaml` (settings, may hold
`${VAR}` references) and `.env` (values of those variables, git-ignored where it sits in a repo). No separate
secrets file, no second settings format. The Docker images are the same for tests and for a VPS deployment.

The Docker path does not follow this today:
- `along env` (`scripts/alongkit/environment.py`, released in `v4.9.5`) keeps its own settings in
  `/srv/along/envs/<name>/env.yaml` and its secrets in a separate `secrets.env` (`SECRETS_ENV_NAME`,
  `SECRETS_TEMPLATE` with `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GITHUB_TOKEN`,
  `TELEGRAM_BOT_TOKEN`), passed to the container through `env_file: [secrets.env]` (`generate_compose_yaml`, ~306).
- The generated compose file and `docker/Dockerfile` (`VOLUME [...]`) mount login volumes `claude_auth:/home/along/.claude`
  and `opencode_auth:/home/along/.opencode`. This contradicts the harness rule that Along-driven runs use host-configured
  inference and no per-harness login (feat--harness-config-only-routing).
- The container has no Along `config.yaml`: nothing mounts one, so inference endpoints, telemetry and feedback settings
  cannot be given to the container the same way as on the host.
- The VPS systemd unit `docker/along-runner.service` reads a third file, `EnvironmentFile=-/etc/along/runner.env`.

Target layout, identical for tests, `along env` and VPS:
- `config.yaml` is bind-mounted read-only at `/home/along/.along/config.yaml` (the container's `ALONG_HOME` config).
- The level's `.env` is passed with the standard Docker mechanism (`env_file:` in compose, `--env-file` for
  `docker run`); its values land in the process environment, the highest variable precedence, so `${VAR}` in the
  config resolves. The `.env` file itself is not mounted.
- Along state (`/home/along/.along` minus the config file) lives in a named volume, never in the mounted config.
- The repository arrives by checkout with its tracked `.along/config.yaml`; its git-ignored `.along/.env`, when used,
  is passed by `env_file` too.

## Requirements
- REQ-1: `along env` MUST keep each environment as `/srv/along/envs/<name>/config.yaml` + `.env` (+ generated `compose.yaml`); `env.yaml` and `secrets.env` MUST NOT be created any more.
- REQ-2: Existing environments MUST be converted once by the shared config migration module (the same one used for host and repo configs): `env.yaml` settings move into a section of the environment's `config.yaml`, `secrets.env` becomes `.env`, with a backup outside any repository.
- REQ-3: The generated compose file MUST bind-mount the environment's `config.yaml` read-only at `/home/along/.along/config.yaml`, pass `.env` through `env_file:`, keep state in a named volume, and MUST NOT mount any runtime login directory (`.claude`, `.opencode`, `.codex`).
- REQ-4: `docker/Dockerfile` MUST NOT declare login-directory volumes; one image serves tests, `along env` and VPS.
- REQ-5: The VPS systemd unit MUST read the environment's `.env` (no separate `runner.env`).
- REQ-6: Docs (`topic--autonomous-environment`, `topic--vps-service-and-access`) MUST describe the one layout; the `.env.example` template lists variable names only.

## Acceptance Criteria
- [x] `along env up` on a fresh name creates only `config.yaml`, `.env` (from template, mode 600) and `compose.yaml`.
- [x] An environment with `env.yaml` + `secrets.env` is migrated once; a rerun changes nothing.
- [x] Generated compose: config ro-mount, `env_file: [.env]`, state volume, no login volumes (test).
- [x] Opt-in Docker test runs the image with `tests/along-home/config.yaml` mounted and `--env-file tests/along-home/.env`.
- [x] Automated tests passing
