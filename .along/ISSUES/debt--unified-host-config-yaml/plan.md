# Plan: One host config file `~/.along/config.yaml`

Execution Mode: Role-Based

## Scope & Architecture

Host-level, non-secret settings move into one file, `~/.along/config.yaml`, read by one loader. Secrets
stay in `~/.along/.env` (and the process environment). Only host files change: repo files
(`.along/config.json`, `.along/config.yaml`, `along.json`) keep their current behaviour.

Today's host readers, found in the code:

| Reader | Reads | Keys |
| :--- | :--- | :--- |
| `diagnostics.py` (`GLOBAL_CONFIG_FILE`, `load_config`, `init_global_config`) | `~/.along/config.json` | `telemetry_enabled`, `auto_redact_secrets`, `default_transport`, `transports.*` |
| `telegram.py` `resolve_settings(global_config=...)` | `~/.along/config.json` | `transports.telegram.*` |
| `repo.py` `configured_context_roots()` | `~/.along/config.json` | `context_roots` |
| `service_config.py` `_discover_host_config_files`, `load_service_config` | `~/.along/service.yaml|yml|json`, `~/.along/config.json`, `ALONG_SERVICE_CONFIG`, `--config` | operational defaults, `host`, `port`, `public_url`, `trusted_proxy`, `operators`, `repos.<key>`, security keys |
| `install.ps1` (line ~368), `install.sh` (line ~297) | seed `~/.along/config.json` from `config/along-config.example.json` | all of the above |

`service.yaml` was never released (absent from `v4.9.5`, the latest tag) and no host has one, so its
support is removed without migration. `config.json` is released: it is converted once.

### Target file

```yaml
# ~/.along/config.yaml - host settings for Along. Secrets go to ~/.along/.env, never here.
version: 1
telemetry:
  enabled: true
  auto_redact_secrets: true
feedback:
  default_transport: file
  transports:
    file: { enabled: true, export_dir: ~/.along/diagnostics/export }
    telegram: { enabled: false, chat_id: "", bot_token_env: TELEGRAM_BOT_TOKEN }
    webhook: { enabled: false, url: "", headers: { Content-Type: application/json } }
context_roots: []
defaults: {}          # runtime / model / effort and other operational keys
service:              # daemon: bind, proxy, operators, per-repo blocks
  host: 127.0.0.1
  port: 8787
  operators: []
  repos: {}
```

Section names are fixed in a schema (`config/along-host-config.schema.json`, JSON Schema validating the
parsed YAML). `inference:` is added later by `feat--host-local-inference-endpoint`.

### Coordination

`feat--explicit-runtime-config-and-cli` (agent antigravity, plan approved, no code yet) ranks
`~/.along/config.json` and `service.yaml` as separate host layers and writes `config.json` from
`along config set --scope host`. After this issue lands its two host layers collapse into `config.yaml`
(`defaults:` top-level, `service.repos.<key>` per repo). This plan adds
`blocked_by: [debt--unified-host-config-yaml]` and a short note to that issue; its plan is revised by
whoever executes it (`along plan revise`), not here.

### Out of scope

- Repo-level `.along/config.json` vs `.along/config.yaml` duplication (separate question, not filed).
- `along config set|unset` (owned by `feat--explicit-runtime-config-and-cli`).

## Steps

### Step 1: Host config module
- New `scripts/alongkit/hostconfig.py`: `host_config_path()` (respects `ALONG_HOME`), `load_host_config()`
  returning a typed, cached view plus warnings; `ruamel.yaml` round-trip load; `write_host_config()`
  atomic via `textio.write_text(atomic=True)` with comments kept.
- Secret guard: keys ending in `token`, `secret`, `password`, `api_key` with literal non-empty values are
  refused with a message naming the key and the `*_env` form to use; `*_env` values resolve through
  `envcfg.load_env_vars` (process env over `~/.along/.env`).
- Schema `config/along-host-config.schema.json`; `validate_host_config()` used by doctor (no new runtime
  dependency: a small structural validator over the schema's required keys and types, like existing
  checks).
- Tests: `tests/test_hostconfig.py` (load, defaults when absent, `ALONG_HOME`, secret refusal,
  `*_env` resolution, comment-preserving write).

### Step 2: Migration from `config.json`
- `hostconfig.migrate_legacy_json()`: when `config.json` exists and `config.yaml` does not, map keys to the
  target layout, move a non-empty `transports.telegram.bot_token` into `~/.along/.env` as
  `TELEGRAM_BOT_TOKEN` (only if that variable is not already set there) and reference it, back up the
  JSON under `~/.along/.migration-backup/<timestamp>/config.json`, write `config.yaml`. Idempotent.
- Called by the installers (`install.ps1`, `install.sh` through the Python entry they already use) and
  lazily by `load_host_config()`. When both files exist, YAML wins and a warning names the stale JSON.
- Tests: fresh host, released host with default values, released host with a bot token, both present,
  rerun is a no-op, unknown legacy keys kept under `legacy:` with a warning instead of dropped.

### Step 3: Switch readers, drop `service.yaml`
- `diagnostics.py`, `telegram.py`, `repo.py` context roots and `service_config.py` read through
  `hostconfig`. `service_config._discover_host_config_files` loses `service.yaml|yml|json`;
  `ALONG_SERVICE_CONFIG` / `--config` stay as explicit overrides pointing at a file of the same YAML
  layout (daemon on a VPS).
- `init_global_config` seeds `config.yaml` (commented template `config/along-host-config.example.yaml`)
  only when absent; `config/along-config.example.json` removed; installers seed the YAML.
- Existing tests that write host `config.json` / `service.yaml` fixtures move to the YAML layout; no
  assertion is weakened.

### Step 4: Doctor, docs, coordination
- `along doctor`: validates `config.yaml`, reports secret literals, a stale `config.json`, and a leftover
  `service.yaml` (told to move its keys under `service:`).
- Docs: `docs/topic--setup-and-workflow.md`, `docs/topic--autonomous-environment.md`,
  `docs/topic--vps-service-and-access.md`, `docs/topic--cli-reference.md`, `CHANGELOG.md` (Unreleased).
- ADR: host settings live in one YAML file, secrets only in `.env` by reference.
- Add `blocked_by` and a note to `feat--explicit-runtime-config-and-cli`.

## Verification Plan
- Unit tests per step (`tests/test_hostconfig.py`, updated `test_service_config*`, `test_diagnostics*`,
  `test_telegram*`, repo context-root tests, installer tests).
- Verify policy: `tests: affected` while iterating; one full suite run before wrap.
- Manual on this machine: reinstall (`install.ps1 -Target all -NoPathUpdate`), check that
  `~/.along/config.yaml` was created from the existing `config.json`, the backup exists, `along doctor`
  is clean, feedback export and telemetry settings are unchanged.

## Requirement -> Step map
- REQ-1 -> Steps 1, 3
- REQ-2 -> Step 1 (guard), Step 2 (token moved to `.env`)
- REQ-3 -> Step 2, Step 4 (doctor warning)
- REQ-4 -> Step 3
- REQ-5 -> Step 1 (schema), Step 3 (seeding), Step 4 (doctor)
- REQ-6 -> Step 1

## Risks
- A host with a hand-edited `config.json` holding keys we do not map: kept under `legacy:` with a warning,
  the original stays in the backup.
- Daemon deployments that already use an unreleased `service.yaml` (only dev machines): doctor names the
  file and the move; no silent loss.
- Conflict with `feat--explicit-runtime-config-and-cli`: handled by `blocked_by`; nothing of its plan is
  implemented yet.
- Rollback: restore `config.json` from the backup and revert the commits; the YAML is ignored by older
  versions.
