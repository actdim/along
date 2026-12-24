---
protocol: along
protocol_version: "4.9.1"
slug: unified-repo-config-yaml
type: debt
status: done
completed: 2026-12-19
priority: high
created: 2026-12-15
updated: 2026-12-19
agent: claude-code
tags: [config, migration, repo-config]
blocked_by: [debt--compose-style-env-references]
related: [debt--unified-host-config-yaml, debt--compose-style-env-references]
plan_status: approved
---

# One repo config file: .along/config.yaml, one migration shared with host

`debt--unified-host-config-yaml` left repo-level config out of scope. The host side is now clean: one
file `~/.along/config.yaml`, one migration (`hostconfig.migrate_legacy_json`, called lazily by
`load_host_config`, by `along config migrate`, by doctor and by `diagnostics`). The repo side is split
(verified 2026-12-15):

- `.along/config.json` (released) is the only file read by `attribution.py`, `budget.py`,
  `entities/decisions.py`, `hooks/config.py` (hook modes, gates), `verify.py` (verify policy and scopes),
  `repo.py` (`subproject.intentional`), `along_version_bump.py` (`release.*`), `commands/doctor.py`
  (verify scopes), `diagnostics.py` and `telegram.py` (repo-local transport overrides).
- `.along/config.yaml` / `.yml` is read by `service_config.py` (operational defaults), `profiles.py`,
  `orchestration_profiles.py` and `telemetry/otlp.py`, each with its own candidate list that also includes
  `config.json`, root `along.yaml` and `along.json`.
- `along config set --scope repo` writes `.along/config.yaml`, while gates, hooks and the verify policy
  read only `.along/config.json`: two files that can disagree, with no rule for which wins.

## Requirements
- REQ-1: Along MUST read all repo-level settings from `.along/config.yaml` through one loader that every current reader of `.along/config.json`, `.along/config.yaml|yml`, `along.yaml` and `along.json` uses.
- REQ-2: An existing `.along/config.json` (and root `along.json` / `along.yaml`, if present) MUST be converted once to `.along/config.yaml` with the same values (comments added from an example), idempotently, by the same migration mechanism as the host file (one shared module, not a second implementation), with `along doctor` warning when both exist.
- REQ-3: The repo migration MUST be a tracked change the operator reviews and commits (it runs from `along config migrate --scope repo` and `along doctor --fix`, never silently from a hook or gate).
- REQ-4: Repo files MUST keep refusing host-only security keys (`REPO_FORBIDDEN_SECURITY_KEYS`) and env references MUST use the syntax of `debt--compose-style-env-references`.
- REQ-5: A JSON schema MUST cover `.along/config.yaml`, and `along init` / `/along-init` MUST create YAML for new repositories.

## Acceptance Criteria
- [x] One repo loader; grep shows no reader of `.along/config.json`, `along.json` or `along.yaml` outside the migration code.
- [x] One migration module serves host and repo files; hermetic tests for repo migration (fresh, released JSON, both present, rerun no-op).
- [x] `along config set --scope repo`, hook modes and verify policy read and write the same file.
- [x] Migration checked on a repository that has a released `.along/config.json` (this repository has none).
- [x] Automated tests passing
