---
protocol: along
protocol_version: "4.9.1"
slug: unified-host-config-yaml
type: debt
status: done
completed: 2026-12-14
priority: high
created: 2026-12-14
updated: 2026-12-14
agent: claude-code
tags: [host-config, configuration, migration, service-config]
blocked_by: []
related: [feat--host-local-inference-endpoint, feat--explicit-runtime-config-and-cli]
plan_status: approved
---

# One host config file: ~/.along/config.yaml

Non-secret host settings are split between two files for historical reasons only:

- `~/.along/config.json` (released since v2.1): telemetry, secret redaction, `along-feedback` transports,
  later also runtime/model defaults. Read by gates, hooks, budget, doctor, orchestration profiles and
  others; seeded by the installer once and owned by the operator afterwards.
- `~/.along/service.yaml` (added 2026-12-08 with the unified daemon): operators, Telegram, per-repo
  settings, host-only security keys. Read by `service_config` and the daemon.

Secrets live in `~/.along/.env`, which is the one justified split: the config can be shown, copied or kept
in dotfiles without leaking keys.

`service.yaml` was never released (not in `v4.9.5`, the latest tag) and no host has one, so it needs no
migration. `config.json` is released and must be migrated. The split already costs us: the precedence
chain in `feat--explicit-runtime-config-and-cli` ranks both files and fixes a double application of
`config.json`. New sections (`inference` from `feat--host-local-inference-endpoint`) should not become a
third place.

## Requirements
- REQ-1: Along MUST read all non-secret host settings from one file, `~/.along/config.yaml`, with the sections of today's `config.json` and `service.yaml` under stable top-level keys, through one loader in `alongkit` that every current reader of either file uses.
- REQ-2: Secrets MUST stay in `~/.along/.env` (or the process environment); `config.yaml` MUST reference them by variable name only, and the loader MUST refuse secret-looking literal values with a message naming the key.
- REQ-3: On first run after upgrade (installer and lazily in the loader), an existing `~/.along/config.json` with no `config.yaml` MUST be converted to `config.yaml` with the same values, the original backed up under `~/.along/.migration-backup/`, idempotently; when both exist, `config.yaml` wins and `along doctor` warns about the stale `config.json`.
- REQ-4: `service.yaml` support MUST be removed outright (unreleased, no migration); its keys and documentation move to `config.yaml`.
- REQ-5: The installer MUST seed `config.yaml` (with comments) only when absent and never overwrite it; the JSON schema MUST cover the YAML file and be used for validation by `along doctor`.
- REQ-6: Writes by Along (for example `along config set --scope host`) MUST preserve comments and ordering (`ruamel.yaml`) and be atomic.

## Acceptance Criteria
- [x] One loader for `~/.along/config.yaml`; every reader of `config.json` / `service.yaml` switched to it; no code path reads `service.yaml`.
- [x] Migration from `config.json` with backup, idempotent, covered by hermetic tests (fresh host, released host, both files present).
- [x] Secret literals in `config.yaml` refused with a clear message; secrets resolved from `.env` / environment.
- [x] Installer seeds a commented `config.yaml`; schema validates it; `along doctor` reports problems and a stale `config.json`.
- [x] Docs (`docs/topic--setup-and-workflow.md`, `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`, CLI reference) describe one file; a new ADR supersedes the two host ranks of ADR-2026-12-14--explicit-runtime-config-and-precedence with the single file.
- [x] Automated tests passing
