---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-20
slug: docker-config-and-env-file
agent: antigravity
branch: feat/release-5-0-planning
commit: 291f74e5
summary: Unify along env and Docker layout around config.yaml (environment section, ro bind), .env (names-only template, env_file, mode 600), state volume, shared yamlcfg migration, and updated docs/tests
issues_advanced: []
issues_completed: [debt--docker-config-and-env-file]
decisions: []
files: [.along/ISSUES/debt--docker-config-and-env-file.md, .along/ISSUES/debt--docker-config-and-env-file/plan.md, config/along-host-config.schema.json, docker/Dockerfile, docker/along-runner.service, docker/entrypoint.sh, docs/topic--autonomous-environment.md, docs/topic--vps-service-and-access.md, scripts/alongkit/commands/env.py, scripts/alongkit/environment.py, scripts/alongkit/hostconfig.py, scripts/alongkit/yamlcfg.py, tests/test_along_env.py, tests/test_docker_image_integration.py, tests/test_docker_scripts.py, tests/test_hostconfig.py]
---

# Session: Docker config and env file

## Summary
Unify along env and Docker layout around config.yaml (environment section, ro bind), .env (names-only template, env_file, mode 600), state volume, shared yamlcfg migration, and updated docs/tests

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

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: docker-config-and-env-file
- 2026-12-19T23:07:39Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-19T23:08:51Z step 1: pending -> in-progress
- 2026-12-19T23:09:12Z edit scripts/alongkit/yamlcfg.py
- 2026-12-19T23:09:13Z edit scripts/alongkit/hostconfig.py
- 2026-12-19T23:09:14Z edit config/along-host-config.schema.json
- 2026-12-19T23:09:42Z edit scripts/alongkit/environment.py
- 2026-12-19T23:10:02Z step 1: in-progress -> passed
- 2026-12-19T23:10:08Z step 2: pending -> in-progress
- 2026-12-19T23:10:19Z edit scripts/alongkit/environment.py
- 2026-12-19T23:10:20Z edit scripts/alongkit/commands/env.py
- 2026-12-19T23:10:32Z step 2: in-progress -> passed
- 2026-12-19T23:10:36Z step 3: pending -> in-progress
- 2026-12-19T23:10:40Z edit docker/Dockerfile
- 2026-12-19T23:10:41Z edit docker/along-runner.service
- 2026-12-19T23:10:42Z edit docker/entrypoint.sh
- 2026-12-19T23:10:58Z step 3: in-progress -> passed
- 2026-12-19T23:11:02Z step 4: pending -> in-progress
- 2026-12-19T23:11:58Z edit tests/test_along_env.py (x2)
- 2026-12-19T23:11:59Z edit tests/test_hostconfig.py
- 2026-12-19T23:12:00Z edit tests/test_docker_scripts.py
- 2026-12-19T23:12:01Z edit tests/test_docker_image_integration.py
- 2026-12-19T23:12:18Z edit docs/topic--autonomous-environment.md
- 2026-12-19T23:12:19Z edit docs/topic--vps-service-and-access.md
- 2026-12-19T23:12:42Z edit tests/test_along_env.py
- 2026-12-19T23:13:29Z step 4: in-progress -> passed
- 2026-12-19T23:13:39Z edit .along/ISSUES/debt--docker-config-and-env-file.md
- 2026-12-19T23:13:54Z edit .along/ISSUES/debt--docker-config-and-env-file/plan.md
- 2026-12-19T23:17:19Z test FAIL (Wrap Quality Gate)
- 2026-12-19T23:20:49Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: Environment Folder Model and Migration

VERDICT: PASS

##### Requirement Traceability
- REQ-1: `scripts/alongkit/environment.py` replaces `ENV_YAML_NAME` / `SECRETS_ENV_NAME` / `SECRETS_TEMPLATE` / `ensure_secrets_file` with `CONFIG_NAME = "config.yaml"`, `DOTENV_NAME = ".env"`, and `ensure_dotenv_file(env_dir, config_text)` producing a names-only template (sorted unique `${NAME}` refs plus `GITHUB_TOKEN`, `TELEGRAM_BOT_TOKEN`) with mode `0o600` on POSIX. No compatibility alias retained.
- REQ-2: `scripts/alongkit/yamlcfg.py` adds `has_legacy_env_files` and `migrate_env_dir(env_dir, *, backup_root=None, now=None) -> bool`, backing up originals to `<backup_root>/<UTC>/envs/<name>/`, merging `env.yaml` into `config.yaml` (`environment:` section, `telegram_chat_id` -> `feedback.transports.telegram.chat_id`) via comment-preserving `edit_yaml_config`, copying/merging `secrets.env` into `.env` (mode `0o600`), and removing legacy files. Called at the start of `env_up`, `env_down`, `env_status`, and `env_update`.
- Schema & Host Config: `environment` added to `hostconfig.ALLOWED_TOP_LEVEL_KEYS`, `_MAPPING_SECTIONS`, `validate_host_config` (`_validate_environment`), and `config/along-host-config.schema.json`.

##### Verification Notes
- Targeted tests: `tests/test_hostconfig.py`, `tests/test_hostconfig_migration.py`, `tests/test_repoconfig_migration.py` -> 46 passed in 2.284s.
- `along lint config/along-host-config.schema.json` -> passed.
- Follow-up for Step 2: replace the bare `except (OSError, ValueError): pass` around `_maybe_migrate_env_dir` in `env_status` with a visible `sys.stderr` warning to comply with ADR-2026-09-09.
- Existing `tests/test_along_env.py` assertions still target the legacy `env.yaml` / `secrets.env` layout and will be updated in Step 4.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [46 tests in test_hostconfig*, test_repoconfig_migration]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: DEGRADED (PASS) [static grep check for legacy env/secret symbols]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 Review: Compose Generation

VERDICT: PASS

##### Requirement Traceability
- REQ-3: `scripts/alongkit/environment.py` `generate_compose_yaml()` now emits:
  - `env_file: [".env"]`
  - `volumes: ["./config.yaml:/home/along/.along/config.yaml:ro", "state:/home/along/.along", "repo:/workspace", "cache:/home/along/.cache"]`
  - top-level `volumes: { state, repo, cache }`
  - `command: ["sleep", "infinity"]` preserved
  - No `.claude`, `.opencode`, `.codex`, `claude_auth`, `opencode_auth`, or `secrets.env`.
- `env_status` reports `has_dotenv` instead of `has_secrets`; `scripts/alongkit/commands/env.py` updated to display `has_dotenv` (`Dotenv:`).
- Step 1 follow-up resolved: `_maybe_migrate_env_dir` failure inside `env_status` now prints a warning to `sys.stderr` instead of silently passing.
- `env_update` emits a one-time notice to `sys.stderr` when migrating legacy files or replacing a `compose.yaml` referencing `claude_auth` / `opencode_auth`, without deleting existing named volumes.

##### Verification Notes
- Static grep over `scripts/` confirms `env.yaml` and `secrets.env` appear only inside `scripts/alongkit/yamlcfg.py` migration helpers; `claude_auth` / `opencode_auth` appear only in `env_update`'s one-time notice.
- `python -m py_compile` succeeded for `environment.py`, `yamlcfg.py`, `hostconfig.py`, and `commands/env.py`.
- `tests/test_along_env.py` updates land in Step 4.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (Step 4 updates tests/test_along_env.py; py_compile passed)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: DEGRADED (PASS) [static grep check caught scripts/alongkit/commands/env.py:146]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 Review: Image and VPS Unit

VERDICT: PASS

##### Requirement Traceability
- REQ-4: `docker/Dockerfile` `VOLUME` line updated to `["/workspace", "/home/along/.along", "/home/along/.cache"]`; no login-directory volumes declared; `ALONG_ENGINE_DIR=/opt/along` and build-time guard `test ! -e /home/along/.along/bin` preserved. All Order 17 runtime/Node/install lines left untouched.
- REQ-5: `docker/along-runner.service` updated from `EnvironmentFile=-/etc/along/runner.env` to `EnvironmentFile=-/home/along/.along/.env`.
- `docker/entrypoint.sh` checks `${ALONG_HOME:-/home/along/.along}/config.yaml` and emits `[Info] No host config at $ALONG_CONFIG_FILE; continuing with defaults` to stderr when missing, continuing with defaults.

##### Verification Notes
- Byte check confirms Unix LF line endings (`hasCR=False`) on `docker/Dockerfile`, `docker/entrypoint.sh`, `docker/along-runner.service`, and `docker/init-firewall.sh`.
- `tests/test_docker_scripts.py`: 10 ran, 5 passed, 5 skipped (no functional bash on PATH).
- New structural test `test_dockerfile_has_no_login_volumes` lands in Step 4.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_docker_scripts.py: 5 passed, 5 skipped]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-4, REQ-5]
- Blast Radius: DEGRADED (PASS) [static grep check]
- Documentation Parity: SKIPPED (Step 4 updates docs)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Step 4 Review: Tests and Docs

VERDICT: PASS

##### Requirement Traceability
- REQ-6: Updated `docs/topic--autonomous-environment.md` (unified `config.yaml` + `.env` pair, container level -> source table, names-only `.env` template, `compose.yaml` layout, automatic migration, legacy login volume notice) and `docs/topic--vps-service-and-access.md` (`docker/along-runner.service` parity and cross-link). `along_kb_sync.py` rebuilt `docs/INDEX.md` and `llms-full.txt`; `--check` passed (828 relative links verified).
- `tests/test_along_env.py`: Migrated all temp cleanup to `hermetic.temp_dir` / `hermetic.along_home` (zero `shutil.rmtree(..., ignore_errors=True)`). Updated existing tests for `config.yaml`, `.env`, `has_dotenv`, and added `test_env_up_fresh_creates_only_pair`, `test_ensure_dotenv_file_template`, `test_compose_standard_layout`, `test_env_update_warns_once_on_legacy_volumes`, and `TestEnvMigration` (`test_legacy_dir_migrates_once`, `test_migration_merges_into_existing_config`, `test_env_status_listing_includes_legacy_dir`).
- `tests/test_hostconfig.py`: Added `test_environment_section_allowed` verifying `environment:` passes validation with zero unknown-key warnings and rejects invalid `environment.gvisor`.
- `tests/test_docker_scripts.py`: Added `test_dockerfile_has_no_login_volumes` verifying LF line endings on `Dockerfile`, `along-runner.service`, and `entrypoint.sh`, exact `VOLUME` list, `ALONG_ENGINE_DIR=/opt/along`, no non-guard `/home/along/.along/bin`, `EnvironmentFile=-/home/along/.along/.env` without `runner.env`, and missing-config message in `entrypoint.sh`.
- `tests/test_docker_image_integration.py`: Added opt-in `TestDockerImageRuntimes.test_config_mount_and_env_file_config_show` (strictly behind `ALONG_DOCKER_TESTS=1`) reusing `along_home.docker_run_args` to verify `along inference show --json`, `along config show`, and that `/home/along/.along/.env` is not mounted.

##### Verification Notes
- Targeted tests (`tests/test_along_env.py`, `tests/test_hostconfig.py`, `tests/test_docker_scripts.py`, `tests/test_docker_image_integration.py`, `tests/test_along_home_config.py`, `tests/test_zz_hermetic_suite.py`, `tests/test_alongkit.py`): 204 ran in 15.921s, OK (skipped=24: bash harness and opt-in `ALONG_DOCKER_TESTS=1` tests).
- Opt-in `ALONG_DOCKER_TESTS=1` suite was NOT executed (skipped by default).
- `python scripts/along_kb_sync.py` and `--check` -> OK.
- `python scripts/along_exec.py lint` on all 14 modified files -> all checks passed.
- `python scripts/along_exec.py sanitize` -> 1705 files scanned, no banned characters.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [204 ran, 24 skipped; test_zz_hermetic_suite + test_alongkit clean]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3, REQ-4, REQ-5, REQ-6]
- Blast Radius: DEGRADED (PASS) [static grep check + test_alongkit helper uniqueness check]
- Documentation Parity: EXECUTED (PASS) [docs/topic--autonomous-environment.md, docs/topic--vps-service-and-access.md, kb-sync --check]
- Clean Typography: EXECUTED (PASS) [1705 files scanned]
