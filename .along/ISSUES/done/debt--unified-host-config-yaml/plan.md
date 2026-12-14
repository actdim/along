# Plan: One host config file `~/.along/config.yaml`

Execution Mode: Role-Based

Revision 2 (2026-12-14): rewritten against the code after `feat--explicit-runtime-config-and-cli` landed
(`along config` CLI, `resolve_operational_defaults()` ranks, ADR-2026-12-14--explicit-runtime-config-and-precedence).
Revision 1 assumed that feature had no code yet.

## Prerequisite

The `feat--explicit-runtime-config-and-cli` changes (issue in `done/`, ADR `explicit-runtime-config-and-precedence`,
`scripts/alongkit/commands/config.py`, `tests/test_config_cli.py`, the `service_config.py` rank rewrite) are
committed on `main` before Step 1 starts. If `git status` still shows them uncommitted, stop and tell the user;
do not commit them under this issue.

## Scope & Architecture

Host-level, non-secret settings move into one file, `~/.along/config.yaml` (resolved
through `service_config.resolve_global_dir()`, so `ALONG_HOME` keeps working), read by one loader module,
`scripts/alongkit/hostconfig.py`. Secrets stay in `~/.along/.env` (and the process environment). Repo files
(`.along/config.json`, `.along/config.yaml`, `along.json`, `along.yaml`) keep their current behaviour.

### Current host readers (verified in code on 2026-12-14)

| # | Reader | File read today | Keys |
| :--- | :--- | :--- | :--- |
| R1 | `diagnostics.py`: `GLOBAL_ALONG_DIR` (line 32, plain `expanduser`, ignores `ALONG_HOME`), `GLOBAL_CONFIG_FILE` (37), `DEFAULT_CONFIG` (39), `ConfigManager.load_config()` (66), `init_global_config(force)` (120) | `~/.along/config.json`, then repo `.along/config.json` deep-merged | `telemetry_enabled`, `auto_redact_secrets`, `default_transport`, `transports.{file,telegram,webhook}` |
| R2 | `along_feedback.py`: `GLOBAL_CONFIG_FILE` alias (52), `config init` calls `init_global_config(force=True)` (363), `config path` (366), error texts naming `config.json` (77, 109) | same as R1 | same as R1 |
| R3 | `telegram.py` `resolve_settings(repo_root, environ, global_config)` (143), default path `expanduser("~/.along/config.json")` (150) | host + repo `.along/config.json` | `transports.telegram.{enabled,bot_token,chat_id}` |
| R4 | `repo.py` `configured_context_roots()` (117), path at 124 | `~/.along/config.json` | `context_roots` |
| R5 | `service_config.py` `_discover_host_config_files()` (574): `config.json`, then first of `service.yaml|yml|json`, then `ALONG_SERVICE_CONFIG`, then `--config`; `_collect_config_layers()` (691) splits them into `host_config_entries` (config.json) and `host_service_entries` | host files above | operational (`runtime`, `model`, `effort`, `roles`, `concurrency`, `worktree`, `poll_interval`, `max_command_age`, `conflict_window`), host section (`host`, `port`, `allow_insecure_bind`, `trusted_proxy`, `public_url`, `cookie_secret`/`session_secret`, `bot_token`, `bot_username`, `chat_id`/`chat_ids`/`allowed_chats`, `operators`; also read from nested `service:`, `daemon:`, `auth:`, `telegram:`, `transports.telegram`), `repos.<key>` |
| R6 | `service_config.resolve_operational_defaults()` (766) and `load_service_config()` (956): rank 1 `host-config` = config.json, rank 2 `host-service` = service.yaml / `ALONG_SERVICE_CONFIG` / `--config`, rank 3 repo, rank 4 `host-repo` = `repos.<key>` of host files, rank 5 env, rank 6 CLI | via R5 | as R5 |
| R7 | `commands/config.py`: `_load_host_json()` / `_save_host_json()` (217-235), `unset --scope host` (430-450), module docstring (6-7), hint text naming `service.yaml` (72) | writes `~/.along/config.json` | top-level `runtime`, `model`, `effort`, `roles.<role>.*` |
| R8 | `install.ps1` (368-373), `install.sh` (297-302): copy `config/along-config.example.json` to `~/.along/config.json` when absent; `install.py planned_files()` docstring (508) and `tests/test_installers.py` (206-209) assert the config is not in the install plan | seeds config.json | all of R1 |
| R9 | `commands/daemon.py` (104): hint text naming host `service.yaml` | - | - |

`.along/service.example.yaml` (repo-tracked example) documents the daemon keys with `${env:...}` secrets.

Not host readers (out of scope, keep as is): `attribution.py`, `budget.py`, `entities/decisions.py`, `gates.py`,
`hooks/config.py`, `lifecycle.py`, `orchestration_profiles.py` (repo default profile), `profiles.py`,
`telemetry/otlp.py`, `verify.py`, `along_version_bump.py`, `doctor.py` repo checks, `webdev/config.py`.

### Target file layout

```yaml
# ~/.along/config.yaml - host settings for Along.
# Secrets never go here: put them in ~/.along/.env and reference them as "${env:NAME}".
version: 1

telemetry:
  enabled: true
  auto_redact_secrets: true

feedback:                      # along-feedback transports
  default_transport: file
  transports:
    file: { enabled: true, export_dir: ~/.along/diagnostics/export }
    telegram: { enabled: false, bot_token: "${env:TELEGRAM_BOT_TOKEN:-}", chat_id: "" }
    webhook: { enabled: false, url: "", headers: { Content-Type: application/json } }

context_roots: []              # [{workspace: <dir>, root: <dir holding .along/>}]

defaults:                      # host operational defaults (rank "host"); along config set --scope host writes here
  # runtime: claude-code
  # model: ""
  # effort: ""
  # roles: { reviewer: { runtime: codex } }
  # concurrency: 1

service:                       # along daemon / dashboard service
  host: 127.0.0.1
  port: 8787
  trusted_proxy: false
  public_url: ""
  cookie_secret: "${env:ALONG_SESSION_SECRET:-}"
  telegram:
    bot_token: "${env:TELEGRAM_BOT_TOKEN:-}"
    bot_username: ""
    allowed_chats: []

repos: {}                      # per-repo host overrides: <full path | dir basename | default>: {runtime, operators, ...}
```

Rules fixed by this plan:

- Top-level keys allowed: `version`, `telemetry`, `feedback`, `context_roots`, `defaults`, `service`, `repos`,
  `legacy` (written only by migration), `inference` (reserved for `feat--host-local-inference-endpoint`,
  accepted as an opaque mapping here). Unknown top-level keys: warning, kept, ignored.
- Secrets: values of keys named `bot_token`, `cookie_secret`, `session_secret`, or ending in `token`, `secret`,
  `password`, `api_key` must be empty or contain an `${env:...}` reference (existing `envcfg` syntax, already used
  by `.along/service.example.yaml`). Keys ending in `_env` hold a variable NAME (for consumers that need the name,
  e.g. `inference.endpoints.*.api_key_env`) and must match `^[A-Za-z_][A-Za-z0-9_]*$`. A literal secret is refused:
  `HostConfigError` naming the dotted key path and the `${env:NAME}` form; doctor prints it as `[FAIL]`.
- Interpolation: `envcfg.interpolate_data()` with the env map from `service_config.load_service_env()`
  (process env over `~/.along/.env`), applied once at load.
- Daemon section isolation: the daemon reads `service.*`, `defaults.*` and `repos.*` only. It no longer picks
  chat ids from the feedback transport (today `_apply_host_section` reads `transports.telegram` of config.json,
  which leaks the feedback `chat_id` into `cfg.chat_ids`). This is an intended behaviour change, listed in
  CHANGELOG.

### Precedence after this issue (supersedes rank 1 + 2 of the 2026-12-14 ADR)

1. `~/.along/config.yaml` `defaults:` + `service:` -> provenance `host-config`
2. Explicit override file `ALONG_SERVICE_CONFIG` / `--config` (same YAML layout) -> provenance `host-override`
3. Repo `along.*` / `.along/config.*` -> `repo:<relpath>`
4. `repos.<key>` of config.yaml, then of the override file -> `host-repo`
5. Env `ALONG_PIPELINE_{RUNTIME,MODEL,EFFORT}` -> `env`
6. CLI / UI / API overrides -> `cli`

`host-service` provenance disappears; tests and docs that assert it move to `host-config` / `host-override`.

### Out of scope

- Repo-level `.along/config.json` vs `.along/config.yaml` duplication.
- The `inference:` section contents (owned by `feat--host-local-inference-endpoint`, which is blocked by this issue).
- New `along config set` keys beyond today's `runtime`, `model`, `effort`, `roles`.

## Steps

### Step 1: `hostconfig` module and schema
- **Owner**: Core config (`scripts/alongkit/hostconfig.py` new, `config/along-host-config.schema.json` new,
  `tests/test_hostconfig.py` new).
- `HOST_CONFIG_NAME = "config.yaml"`, `LEGACY_JSON_NAME = "config.json"`.
- `host_config_path(global_dir=None, environ=None) -> Optional[str]` via `service_config.resolve_global_dir()`
  (returns None in hermetic tests without HOME; callers treat None as "no host config").
- `@dataclass(frozen=True) HostConfig`: `path`, `raw` (interpolated plain dict), `telemetry`, `feedback`,
  `context_roots: List[Tuple[str, str]]`, `defaults: Dict`, `service: Dict`, `repos: Dict`, `inference: Dict`,
  `warnings: Tuple[str, ...]`, `source: Literal["yaml", "legacy-json", "absent"]`.
- `load_host_config(*, global_dir=None, environ=None, migrate=True) -> HostConfig`: run migration (Step 2) when
  `migrate`, parse YAML with `bootstrap.require("ruamel.yaml")` (`typ="rt"`), check secrets on the RAW data (before
  interpolation, so `${env:...}` passes and literals fail), then interpolate, then fill defaults
  (`DEFAULTS` constant mirroring today's `diagnostics.DEFAULT_CONFIG` values). Absent file -> defaults,
  `source="absent"`. Parse error -> `HostConfigError` with path and line.
- Cache: `functools.lru_cache` keyed on `(path, mtime_ns, size)`; `clear_cache()` for tests.
- `check_secrets(raw) -> List[str]` (dotted paths of literal secrets) and `validate_host_config(raw) -> List[str]`
  (structural checks from the schema: top-level key types, `context_roots` items, `service.port` int 1-65535,
  `repos` mapping). No `jsonschema` dependency: the schema file is the documented contract, the validator is a
  small hand-written walker over it (same approach as existing doctor checks); a test asserts every top-level
  key in the schema is handled by the validator.
- `edit_host_config(mutator: Callable[[CommentedMap], None], *, global_dir=None) -> str`: round-trip load
  (create from the example template when absent), apply, refuse if `check_secrets` finds a literal, dump,
  `textio.write_text(path, text, atomic=True, newline="\n")`. Comments and key order kept.
- Tests (`tests/test_hostconfig.py`, all with `ALONG_HOME` in a temp dir, no real `~`): absent -> defaults;
  `ALONG_HOME` respected; `${env:X}` resolved from `.env` and from process env (process wins); literal
  `bot_token` refused with key path in message; `*_env` name validated; unknown top-level key -> warning;
  `edit_host_config` keeps a comment and key order; atomic write leaves no temp file; cache invalidates on
  mtime change; schema and validator cover the same top-level keys.

### Step 2: Migration from `~/.along/config.json`
- **Owner**: Core config (`hostconfig.py`, `tests/test_hostconfig_migration.py` new).
- `migrate_legacy_json(*, global_dir=None, now=None) -> MigrationResult(status, yaml_path, backup_path,
  moved_env_vars, legacy_keys, warnings)`; `status` in `{"none", "migrated", "stale-json"}`.
  - No JSON -> `none`. JSON and YAML both present -> `stale-json` (no write; warning naming the JSON).
  - JSON only -> map keys:

    | config.json | config.yaml |
    | :--- | :--- |
    | `telemetry_enabled` | `telemetry.enabled` |
    | `auto_redact_secrets` | `telemetry.auto_redact_secrets` |
    | `default_transport` | `feedback.default_transport` |
    | `transports.*` | `feedback.transports.*` |
    | `context_roots` | `context_roots` |
    | `runtime`, `model`, `effort`, `roles`, `concurrency`, `worktree`, `poll_interval`, `max_command_age`, `conflict_window` | `defaults.*` |
    | `host`, `port`, `allow_insecure_bind`, `trusted_proxy`, `public_url`, `operators`, `service.*`, `daemon.*`, `auth.*` | `service.*` |
    | `repos` | `repos` |
    | `$schema`, `version` | dropped (`version: 1` written) |
    | anything else | `legacy.<key>` + warning |

  - Literal secrets found in the JSON (`transports.telegram.bot_token`, `cookie_secret`, `bot_token`, any key
    matching the secret rule): append `NAME=value` to `~/.along/.env` only if `NAME` is not already defined
    there (default names: `TELEGRAM_BOT_TOKEN`, `ALONG_SESSION_SECRET`; others `ALONG_<DOTTED_PATH_UPPER>`),
    write `${env:NAME}` into the YAML. Values are never printed or logged; results report names only.
  - Back up the JSON to `~/.along/.migration-backup/<UTC yyyymmddTHHMMSSZ>/config.json`, then write the YAML
    (header comment from the example template + migrated data), then remove `config.json`. Order guarantees a
    crash leaves either the JSON or (backup + YAML).
  - Idempotent: second call returns `none` (JSON gone) and changes nothing.
- Called lazily by `load_host_config(migrate=True)` and explicitly by a new `along config migrate` subcommand
  (prints status, backup path, moved variable names; exit 0, or 1 on error). Installers do NOT migrate (they
  have no Python step for config); the first `along` command does.
- Tests: fresh host; released default JSON (identical to `config/along-config.example.json`); JSON with a
  telegram token -> token in `.env`, `${env:TELEGRAM_BOT_TOKEN}` in YAML, value absent from stdout/stderr;
  `.env` already defines the name -> not overwritten, warning; JSON with `runtime: codex` and `roles` ->
  `defaults`; unknown key -> `legacy`; both files -> `stale-json`, nothing written; rerun is a no-op;
  backup content equals the original bytes.

### Step 3: Switch every reader, drop `service.yaml`
- **Owner**: Integration (`diagnostics.py`, `along_feedback.py`, `telegram.py`, `repo.py`, `service_config.py`,
  `commands/config.py`, `commands/daemon.py`, installers, `config/` examples, existing tests).
- R1 `diagnostics`: `GLOBAL_ALONG_DIR` via `repo.global_along_dir()` honouring `ALONG_HOME` (or
  `service_config.resolve_global_dir()`); `GLOBAL_CONFIG_FILE` -> `config.yaml`; `load_config()` builds the
  same flat dict shape as today from `HostConfig` (`telemetry.enabled` -> `telemetry_enabled`,
  `feedback.*` -> top-level `default_transport` / `transports`), then the repo `.along/config.json` merge and
  env overrides stay as they are. `init_global_config(force)` seeds the YAML only when absent; `force=True` no
  longer overwrites an existing file (prints that it exists).
- R2 `along_feedback.py`: `config path` prints the YAML path; error texts say `~/.along/config.yaml` and
  `${env:TELEGRAM_BOT_TOKEN}`; `config show` output unchanged in shape.
- R3 `telegram.resolve_settings`: the `global_config` parameter becomes a `HostConfig` or None (default: load);
  reads `feedback.transports.telegram`. Repo `.along/config.json` part unchanged.
- R4 `repo.configured_context_roots()`: reads `HostConfig.context_roots`. Import kept lazy inside the function
  (`repo` is imported by `service_config`; avoid a cycle).
- R5/R6 `service_config`: `_discover_host_config_files()` returns `config.yaml` (via `hostconfig`) plus the
  override file; `service.yaml|yml|json` discovery and the `config.json` path are removed. `_collect_config_layers()`
  feeds rank 1 from `defaults` + `service` (+ `repos` for rank 4) of `HostConfig`; the override file is parsed
  with the same YAML layout and also accepts the old flat daemon layout (top-level `host`, `port`, `telegram`,
  `operators`) for VPS files, with a deprecation warning. `_apply_host_section` stops reading
  `transports.telegram`. Provenance labels per the precedence section. Docstrings updated.
- R7 `commands/config.py`: `_load_host_json` / `_save_host_json` replaced by `hostconfig.edit_host_config`;
  `set|unset --scope host` write under `defaults:` (`defaults.roles.<role>` for `--role`); `show` prints the
  YAML path; hint text at 72 says security keys belong in `~/.along/config.yaml` `service:` / `repos:`.
- R8 installers: seed `~/.along/config.yaml` from `config/along-host-config.example.yaml` only when neither
  `config.yaml` nor `config.json` exists (an existing JSON is migrated by the first `along` run). Delete
  `config/along-config.example.json`. `install.py planned_files()` docstring and `tests/test_installers.py`
  assert `config.yaml` is not in the install plan (and not uninstalled).
- R9 `commands/daemon.py` hint: "in `~/.along/config.yaml` `service:`".
- `.along/service.example.yaml` is removed; its daemon keys and comments move into
  `config/along-host-config.example.yaml` (the single example, used by installers and `edit_host_config`).
  Update references in docs.
- Existing tests that write host `config.json` / `service.yaml` fixtures move to `config.yaml`:
  `test_service_auth.py`, `test_config_cli.py`, `test_dashboard_runs_api.py`, `test_orchestrator.py`,
  `test_feedback.py`, `test_telegram.py`, `test_autonomous_gate_profile.py`, `test_hook_activation.py`,
  `test_installers.py` (grep `service.yaml`, `config.json`, `GLOBAL_CONFIG_FILE`, `host-service` under `tests/`
  for the full list). Assertions are translated, never dropped or weakened; a test that asserted `service.yaml`
  discovery becomes a test that `service.yaml` is ignored and doctor warns.

### Step 4: Doctor, docs, decision record
- **Owner**: Docs & diagnostics (`commands/doctor.py`, `docs/`, `.along/DECISIONS/`, `CHANGELOG.md`,
  `skills/along-feedback/SKILL.md`).
- `along doctor` host section: `[OK]` path + `source`; `[FAIL]` literal secrets (key paths only) and parse /
  validation errors; `[WARN]` stale `config.json` next to `config.yaml` (with the backup command), leftover
  `service.yaml|yml|json` (move its keys under `service:` / `repos:`), unknown top-level keys, non-empty
  `legacy:`.
- Docs updated (grep `~/.along/config.json`, `service.yaml`, `host-service`): `docs/topic--setup-and-workflow.md`,
  `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`, `docs/topic--cli-reference.md`
  (`along config migrate`, host scope path), `docs/topic--multi-runtime-orchestration.md` (precedence table),
  `docs/topic--runtime-hooks-and-gates.md`, `skills/along-feedback/SKILL.md`, `CHANGELOG.md` Unreleased
  (breaking: host config file, `service.yaml` removed, daemon no longer reads the feedback telegram chat id,
  `along-feedback config init` no longer overwrites).
- ADR via `/along-decision-sync`: "Host settings live in one YAML file; secrets only in `.env` by reference",
  superseding ranks 1-2 of `explicit-runtime-config-and-precedence` (new ADR with `supersedes`, the old ADR is
  not edited). Historical ADRs that name `config.json` stay untouched.
- Projections synced (`along issue sync`, decision sync), `along lint` clean.

## Verification Plan
- Per step: `ALONG_TEST_MODE=affected python .along/scripts/test.py <changed files> -q`.
- Step 1-2 gate: `tests/test_hostconfig.py`, `tests/test_hostconfig_migration.py` green.
- Step 3 gate: affected suites above plus `tests/test_alongkit.py` (helpers live in alongkit) green.
- Before wrap: one full run `python .along/scripts/test.py -q` (verify policy `tests: affected` while iterating).
- Grep check before wrap: no `service.yaml` reader and no host `config.json` path outside `hostconfig.py`
  migration code (`grep -rn "service\.ya\?ml\|\"config\.json\"" scripts/`), only repo-level `config.json` left.
- Manual on this machine (after full suite): `install.ps1 -Target all -NoPathUpdate`; `along doctor` migrates
  `~/.along/config.json` -> `config.yaml`, backup exists under `~/.along/.migration-backup/`, `along doctor`
  is clean on second run, `along config show` shows the same runtime as before, `along-feedback config show`
  shows the same transports.

## Requirement -> Step map
- REQ-1 (one file, one loader, every reader) -> Steps 1, 3
- REQ-2 (secrets only in `.env`, literals refused) -> Step 1 (guard), Step 2 (move to `.env`), Step 4 (doctor)
- REQ-3 (migration, backup, idempotent, YAML wins + warning) -> Step 2, Step 4
- REQ-4 (`service.yaml` removed) -> Step 3, Step 4 (doctor warning, docs)
- REQ-5 (installer seeds commented YAML, schema, doctor validates) -> Steps 1, 3, 4
- REQ-6 (comment-preserving atomic writes) -> Step 1 (`edit_host_config`), Step 3 (`along config set`)

## Risks
- Import cycle `repo` <-> `hostconfig` <-> `service_config`: `hostconfig` imports `service_config` only inside
  functions; `repo.configured_context_roots()` imports `hostconfig` lazily. Covered by `tests/test_alongkit.py`.
- Hooks read context roots on every event: the mtime cache keeps it to one `stat` per call; no YAML parse on the
  hot path when unchanged.
- Hand-edited `config.json` with unmapped keys: kept under `legacy:`, original in the backup, doctor warns.
- VPS daemons using an explicit flat `--config` file: still accepted with a deprecation warning.
- Feedback `chat_id` no longer authorizes daemon chats: documented as breaking in CHANGELOG; operators move it to
  `service.telegram.allowed_chats`.
- Rollback: restore `config.json` from the backup, delete `config.yaml`, revert the commits.
