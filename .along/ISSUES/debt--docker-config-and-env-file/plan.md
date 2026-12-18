# Plan: Docker and along env use the standard config.yaml + .env pair

Execution Mode: Role-Based
Order: 17b (after bug--linux-container-acp-hook-gaps, before bug--codex-acp-headless-gaps)
Depends on: debt--unified-repo-config-yaml (Order 8, shared `yamlcfg` migration engine), feat--repo-test-along-home (Order 16, test layout and Docker helpers), bug--linux-container-acp-hook-gaps (Order 17, Dockerfile changes land first)
Touches: `scripts/alongkit/environment.py`, `scripts/alongkit/yamlcfg.py`, `scripts/alongkit/hostconfig.py` (allowed key `environment`), `config/along-host-config.schema.json`, `docker/Dockerfile`, `docker/along-runner.service`, `docker/entrypoint.sh`, `tests/test_along_env.py`, `tests/test_hostconfig.py`, `tests/test_docker_scripts.py`, `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`

## Problem & Root Cause (verified in code)
- `along env` (`scripts/alongkit/environment.py`, shipped in `v4.9.5`) stores deployment settings in `env.yaml`
  (`ENV_YAML_NAME`, `load_env_config` ~119, `save_env_config` ~206) and secrets in `secrets.env`
  (`SECRETS_ENV_NAME` ~34, `SECRETS_TEMPLATE` ~42, `ensure_secrets_file` ~251). `env_up` (~380) writes both.
- `generate_compose_yaml` (~265) sets `env_file: ["secrets.env"]` and mounts `claude_auth:/home/along/.claude`,
  `opencode_auth:/home/along/.opencode`, `repo:/workspace`, `cache:/home/along/.cache`. No Along `config.yaml` is
  mounted, so the container has no inference, telemetry or feedback settings except raw env vars.
- `docker/Dockerfile` declares `VOLUME ["/workspace", "/home/along/.claude", "/home/along/.opencode", "/home/along/.cache"]`.
- `docker/along-runner.service` reads a third file: `EnvironmentFile=-/etc/along/runner.env`.

## Design / Decisions
1. **What `along env` is**: a deployment command, not a config level. For Along inside the container, the
   environment folder IS the host level: its `config.yaml` becomes the container's `~/.along/config.yaml`, its `.env`
   feeds the process environment. The repo level is the cloned repo's tracked `.along/config.yaml`.
2. **Environment folder** `/srv/along/envs/<name>/`: `config.yaml` (Along host config for the container plus a
   top-level `environment:` section), `.env` (mode 600), generated `compose.yaml`. Nothing else.
3. **`environment:` section** carries today's `env.yaml` fields: `name`, `repo`, `branch`, `runtimes`,
   `egress_allowlist`, `image`, `gvisor`. `along env` reads it to generate compose; Along inside the container ignores
   it (`environment` is added to `hostconfig.ALLOWED_TOP_LEVEL_KEYS` and the schema so validation passes).
   `telegram_chat_id` moves to the existing `feedback.transports.telegram.chat_id`.
4. **Compose layout** (same as tests, Order 16):
   - `./config.yaml:/home/along/.along/config.yaml:ro` (file bind inside the state volume);
   - `env_file: [.env]` (values reach the process environment, highest variable precedence; `.env` is not mounted);
   - named volumes `state:/home/along/.along`, `repo:/workspace`, `cache:/home/along/.cache`;
   - no `.claude`, `.opencode`, `.codex` volumes; harness access goes through host-configured inference
     (feat--harness-config-only-routing).
5. **Template**: `.env` is created from a names-only template (no values): inference keys referenced by the config
   (`${...}` names), `GITHUB_TOKEN`, `TELEGRAM_BOT_TOKEN`. `ALONG_AUTONOMOUS=1` stays in compose `environment:`.
6. **Migration (REQ-2)**: one step of the shared migration engine (`yamlcfg`, introduced by Order 8), run
   automatically by every `along env` subcommand on an environment folder that still has `env.yaml` or `secrets.env`
   (untracked host files, same policy as the host config):
   `env.yaml` -> `config.yaml` `environment:` section (merged into an existing `config.yaml` if present),
   `secrets.env` -> `.env` (renamed; mode 600), originals backed up to `~/.along/.migration-backup/<UTC>/envs/<name>/`,
   compose regenerated. Idempotent.
7. **Bare-VPS systemd unit** (Along installed on the VPS itself, no container): the VPS user's `~/.along/` is its
   host pair, so `EnvironmentFile` points at `/home/along/.along/.env` and `/etc/along/runner.env` is dropped.

## Steps

### Step 1: Environment folder model and migration (REQ-1, REQ-2)
- **Files**: `scripts/alongkit/environment.py`, `scripts/alongkit/yamlcfg.py`, `scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`
- Replace `ENV_YAML_NAME` / `SECRETS_ENV_NAME` with `CONFIG_NAME = "config.yaml"` and `DOTENV_NAME = ".env"`.
- `load_env_config` / `save_env_config` read and write the `environment:` section of `config.yaml` with the
  comment-preserving editor from `yamlcfg`; validation rules stay the same (env name, egress hosts, image, gvisor).
- `ensure_dotenv_file` creates `.env` from the names-only template (mode 600 on POSIX).
- `migrate_env_dir(env_dir)` in `yamlcfg` (one migration module) as in Design 6; called at the start of
  `env_up`, `env_down`, `env_status`, `env_update`.
- Add `environment` to `ALLOWED_TOP_LEVEL_KEYS` and the host schema (object, the fields above).
- Current anchors (verified 2026-12-18): `ENV_YAML_NAME` line 33, `SECRETS_ENV_NAME` line 34, `SECRETS_TEMPLATE`
  line 42, `load_env_config` line 119 (`telegram_chat_id` parsed at line 162), `save_env_config` line 206,
  `ensure_secrets_file` line 251, `generate_compose_yaml` line 265 (`env_file` line 306, volumes lines 308-313,
  top-level `volumes` lines 319-324), `env_up` line 380 (`ensure_secrets_file` call line 412), `env_down` line 445,
  `env_status` line 491 (`has_secrets` lines 510-533), `env_update` line 613; `hostconfig.ALLOWED_TOP_LEVEL_KEYS`
  line 35.
- Exact signatures: `ensure_dotenv_file(env_dir: str, config_text: str) -> str` (template = sorted unique `${NAME}`
  names found in `config_text` plus `GITHUB_TOKEN`, `TELEGRAM_BOT_TOKEN`, each as `NAME=`; never overwrites an existing
  `.env`); `yamlcfg.migrate_env_dir(env_dir: str, *, backup_root: Optional[str] = None) -> bool` (returns True when it
  changed anything; `backup_root` defaults to `<ALONG_HOME>/.migration-backup/<UTC>/envs/<name>/`; tests pass a temp
  path).
- `ensure_secrets_file` is renamed to `ensure_dotenv_file`; no alias is kept (internal API, only `env_up` calls it).
- Fields carried over from earlier plans into the `environment:` section and the validator: `extra_hosts`
  (feat--repo-test-along-home, Order 16, list of `name:host-gateway` / `name:IPv4`) and the `host:port` /
  `CIDR:port` forms of `egress_allowlist` (Order 16). The runner `command: ["sleep", "infinity"]` added by
  bug--linux-container-acp-hook-gaps (Order 17) stays in `generate_compose_yaml`.

### Step 2: Compose generation (REQ-3)
- **Files**: `scripts/alongkit/environment.py`
- `generate_compose_yaml`: config ro bind, `env_file: [".env"]`, volumes `state`, `repo`, `cache`; drop
  `claude_auth`, `opencode_auth`. Keep firewall/egress, `ALONG_*` environment mapping, gvisor.
- `env_status` reports `has_dotenv` instead of `has_secrets`.

### Step 3: Image and VPS unit (REQ-4, REQ-5)
- **Files**: `docker/Dockerfile`, `docker/along-runner.service`, `docker/entrypoint.sh`
- Dockerfile: `VOLUME ["/workspace", "/home/along/.along", "/home/along/.cache"]`; no login dirs. Rebase on the
  Order 17 Dockerfile changes.
- `entrypoint.sh`: if `/home/along/.along/config.yaml` is missing, print a clear message and continue with defaults
  (tests that run without config still work).
- `along-runner.service`: `EnvironmentFile=-/home/along/.along/.env`.

### Step 4: Tests and docs (REQ-6)
- **Files**: `tests/test_along_env.py`, `tests/test_docker_scripts.py`, `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`
- Hermetic tests (temp base dir, no Docker): fresh `env up --no-compose` creates only `config.yaml`, `.env`,
  `compose.yaml`; legacy folder migrates once (backup present, rerun no-op, values preserved, `.env` mode 600);
  compose has the ro bind, `env_file`, `state` volume and no login volumes.
- Fixtures: `base_dir = hermetic.temp_dir(self, "envs")`, `ALONG_HOME = hermetic.along_home(self)` (Order 10 helpers in
  `tests/hermetic.py`); `environment.env_up(name, base_dir=base_dir, run_compose=False)` (the "no compose" path is
  the `run_compose=False` argument, line 385). Never `/srv/along` or the real `~/.along`.
- Existing tests that pin the old layout and are updated (in scope, they encode `env.yaml` / `secrets.env`):
  `TestEnvConfigAndCompose.test_save_and_load_config_stays_under_20_lines` (line 63),
  `test_ensure_secrets_file_template` (line 91, becomes `test_ensure_dotenv_file_template`),
  `test_generate_compose_yaml_deterministic` (line 114), `TestEnvLifecycle.test_env_up_creates_structure` (line 322),
  `test_env_status_single_and_listing` (line 354, `has_dotenv`), `test_env_update_refreshes_compose` (line 373).
- New test methods (`tests/test_along_env.py`):
  - `TestEnvLifecycle.test_env_up_fresh_creates_only_pair`: `sorted(os.listdir(env_dir)) == [".env", "compose.yaml", "config.yaml"]`; `.env` mode `0o600` on POSIX (skip the mode check on Windows); `config.yaml` has `environment.name == name`.
  - `TestEnvConfigAndCompose.test_ensure_dotenv_file_template`: template lines are `NAME=` only (regex `^[A-Z0-9_]+=$` for every non-comment line), include every `${NAME}` from the config plus `GITHUB_TOKEN`, `TELEGRAM_BOT_TOKEN`; an existing `.env` is not overwritten.
  - `TestEnvMigration.test_legacy_dir_migrates_once`: seed `env.yaml` (with `telegram_chat_id: 42`, `egress_allowlist`) and `secrets.env` (`GITHUB_TOKEN=abc`); after `env_status`, `env.yaml` / `secrets.env` are gone, `config.yaml` `environment:` holds the old fields, `feedback.transports.telegram.chat_id == "42"`, `.env` contains `GITHUB_TOKEN=abc`, backup dir under the temp `backup_root` holds both originals; a second call returns False and leaves `config.yaml` / `.env` byte-identical.
  - `TestEnvMigration.test_migration_merges_into_existing_config`: an existing `config.yaml` with `inference:` keeps that section and its comments after migration.
  - `TestEnvConfigAndCompose.test_compose_standard_layout`: runner `volumes` == `["./config.yaml:/home/along/.along/config.yaml:ro", "state:/home/along/.along", "repo:/workspace", "cache:/home/along/.cache"]` (order as emitted, assert exact list), `env_file == [".env"]`, `command == ["sleep", "infinity"]`, top-level volumes `{"state", "repo", "cache"}`, and no string containing `.claude`, `.opencode`, `.codex`, `secrets.env` anywhere in the YAML text.
  - `tests/test_hostconfig.py` `test_environment_section_allowed`: a host config with an `environment:` mapping loads without an unknown-key error.
  - `tests/test_docker_scripts.py` `TestDockerScriptsStructural.test_dockerfile_has_no_login_volumes`: the `VOLUME` line is exactly `["/workspace", "/home/along/.along", "/home/along/.cache"]`; `along-runner.service` has `EnvironmentFile=-/home/along/.along/.env` and no `runner.env`; `entrypoint.sh` contains the missing-config message.
- Opt-in Docker test (`ALONG_DOCKER_TESTS=1`) reuses Order 16 helpers: `docker run --env-file tests/along-home/.env
  -v tests/along-home/config.yaml:/home/along/.along/config.yaml:ro` and checks `along config show` inside.
- Docs describe the one layout and the table "container level -> source"; run `along kb-sync`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_along_env.py tests/test_docker_scripts.py tests/test_hostconfig.py -q`
- Opt-in: `ALONG_DOCKER_TESTS=1 python .along/scripts/test.py tests/test_docker_image_integration.py -q`
- `along lint`, `along sanitize`, `python scripts/along_kb_sync.py --check`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 env folder is `config.yaml` + `.env` | 1 |
| REQ-2 one-time migration through the shared module | 1 |
| REQ-3 compose: ro config, env_file, state volume, no login volumes | 2 |
| REQ-4 Dockerfile without login volumes, one image | 3 |
| REQ-5 VPS unit reads the `.env` of the host pair | 3 |
| REQ-6 docs and names-only template | 1, 4 |

## Risks & Edge Cases
- **Running environments lose their harness logins** (`claude_auth`, `opencode_auth` volumes): after the change
  harnesses work only through configured inference. `along env update` prints this once; the old named volumes are
  left in place (not deleted) so the operator can remove them by hand.
- **File bind inside a named volume**: Docker allows a file bind mount over a path inside a volume; the config is
  read-only, Along never writes `config.yaml` inside the container (`along config set` there must fail with a clear
  message pointing to the environment folder on the host).
- **Windows hosts** use Docker Desktop paths; tests build mount strings through the Order 16 helper.

- **State volume shadows image-installed files (open, reported to coordinator)**: the named volume
  `state:/home/along/.along` is filled from the image only on first creation. Order 17 installs Along into
  `/home/along/.along` (`install.sh` writes `bin/along_hook.py`, `rules/`, the install manifest there), so after an
  image upgrade (`along env update`) the old volume keeps the old engine and hook script. No safe default without a
  design change (e.g. install the engine outside `~/.along`, or refresh `bin/` from the entrypoint); the executor
  must not invent one. Implement the plan as written and leave this for the operator.

## Decisions taken
- Q1: deployment fields live in the `environment:` section of the same `config.yaml` (one pair of files), no separate
  deployment file. (default, operator may override)
- Q2: the bare-VPS (no container) unit reads `/home/along/.along/.env`. (default, operator may override)
- Operator decisions 2026-12-18 applied: one image for tests, `along env` and VPS; `config.yaml` read-only bind at
  `/home/along/.along/config.yaml`; `.env` via `env_file` / `--env-file`, never mounted; state in a named volume; no
  login volumes; root `<repo>/.env` is never read.

## Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_along_env.py tests/test_hostconfig.py -q` -> pass (Steps 1-2).
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docker_scripts.py -q` -> pass (Step 3).
3. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docker_image_integration.py -q` -> Docker classes skipped without `ALONG_DOCKER_TESTS=1`.
4. Opt-in: `ALONG_DOCKER_TESTS=1 python .along/scripts/test.py tests/test_docker_image_integration.py -q` -> the config-mount test passes (`along config show` inside lists the test endpoints).
5. `along lint config/along-host-config.schema.json docs/topic--autonomous-environment.md docs/topic--vps-service-and-access.md` -> clean.
6. `along sanitize` -> clean; `along kb-sync`; `python scripts/along_kb_sync.py --check` -> clean.

## Definition of done
- [ ] AC1: `env_up` on a fresh name creates only `config.yaml`, `.env` (template, mode 600) and `compose.yaml` (`test_env_up_fresh_creates_only_pair`, `test_ensure_dotenv_file_template`).
- [ ] AC2: a legacy `env.yaml` + `secrets.env` folder is migrated once with a backup; a rerun changes nothing (`test_legacy_dir_migrates_once`, `test_migration_merges_into_existing_config`).
- [ ] AC3: compose has the ro config bind, `env_file: [.env]`, `state` volume and no login volumes (`test_compose_standard_layout`).
- [ ] AC4: opt-in Docker test runs the image with `tests/along-home/config.yaml` mounted `:ro` and `--env-file tests/along-home/.env`.
- [ ] AC5: commands 1-3, 5-6 pass.
- [ ] REQ-4 / REQ-5: Dockerfile `VOLUME` without login dirs and `along-runner.service` reads `/home/along/.along/.env` (`test_dockerfile_has_no_login_volumes`).

## Do not
- Do not keep writing or reading `env.yaml` / `secrets.env` outside `yamlcfg.migrate_env_dir`; do not keep a compatibility alias.
- Do not mount `.env` into the container, and do not add any `.claude`, `.opencode`, `.codex` volume.
- Do not delete the operator's old named volumes (`claude_auth`, `opencode_auth`); only print the notice.
- Do not change the Dockerfile runtimes, Node version, install step or `ALONG_CONTAINER` (Order 17), or firewall / egress parsing (Order 16).
- Do not write a second migration module or a second YAML editor; use `yamlcfg` from Order 8.
- Do not touch `/srv/along` or the real `~/.along` in tests; do not hand-edit projections.
