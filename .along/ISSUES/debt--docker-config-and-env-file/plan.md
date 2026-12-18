# Plan: Docker and along env use the standard config.yaml + .env pair

Execution Mode: Role-Based
Order: 17b (after bug--linux-container-acp-hook-gaps, before bug--codex-acp-headless-gaps)
Depends on: debt--unified-repo-config-yaml (Order 8, shared `yamlcfg` migration engine), feat--repo-test-along-home (Order 16, test layout and Docker helpers), bug--linux-container-acp-hook-gaps (Order 17, Dockerfile changes land first)
Touches: `scripts/alongkit/environment.py`, `scripts/alongkit/yamlcfg.py`, `scripts/alongkit/hostconfig.py` (allowed key `environment`), `config/along-host-config.schema.json`, `docker/Dockerfile`, `docker/along-runner.service`, `docker/entrypoint.sh`, `tests/test_along_env.py`, `tests/test_docker_scripts.py`, `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`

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

## Open questions for the operator
- Q1: Keep deployment fields in the `environment:` section of the same `config.yaml` (one pair of files) rather
  than a separate deployment file? Proposed default: yes.
- Q2: Bare-VPS (no container) unit reads `~along/.along/.env`? Proposed default: yes.
