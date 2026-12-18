# Plan: Unified repository configuration (`.along/config.yaml`) and shared host/repo migration engine

Execution Mode: Role-Based
Order: 8
Depends on: debt--compose-style-env-references (Order 7: final `${VAR}` syntax, escape-aware `has_env_ref`, `check_env_var_names` removed)
Touches: scripts/alongkit/yamlcfg.py (new), scripts/alongkit/repoconfig.py (new), scripts/alongkit/hostconfig.py, scripts/alongkit/envcfg.py, scripts/alongkit/attribution.py, scripts/alongkit/budget.py, scripts/alongkit/entities/decisions.py, scripts/alongkit/hooks/config.py, scripts/alongkit/profiles.py, scripts/alongkit/verify.py, scripts/alongkit/repo.py, scripts/along_version_bump.py, scripts/alongkit/commands/doctor.py, scripts/alongkit/diagnostics.py, scripts/alongkit/telegram.py, scripts/alongkit/service_config.py, scripts/alongkit/commands/config.py, scripts/alongkit/orchestration_profiles.py, scripts/alongkit/telemetry/otlp.py, scripts/alongkit/webdev/config.py, scripts/along_init.py, scripts/along_hook.py, scripts/alongkit/gates.py, scripts/alongkit/lifecycle.py, scripts/migrate_protocol.py, config/along-repo-config.schema.json (new), config/along-repo-config.example.yaml (new), tests/test_repoconfig.py (new), tests/test_repoconfig_migration.py (new), tests/test_config_cli.py, existing tests that seed `.along/config.json`, docs/topic--setup-and-workflow.md, docs/topic--cli-reference.md, docs/topic--runtime-hooks-and-gates.md, docs/topic--multi-runtime-orchestration.md, docs/topic--vps-service-and-access.md, docs/topic--webdev-verification.md, skills/along-init/SKILL.md, skills/along-feedback/SKILL.md, CHANGELOG.md
Overlap note: Orders 11 (`repo.is_intentional_subproject` caller, `gates.py`, `lifecycle.py`) and 12 (`gates.py`, `lifecycle.py`) land after this plan and rebase on it.

Commit per step (engine, migration, reader switch, docs): about 20 files cross several subsystems, and a per-step commit keeps each diff reviewable and revertible.

Order in Line B: #2 (depends on `debt--compose-style-env-references` so validation, secret extraction, and examples use final Docker Compose `${VAR}` syntax)

## Prerequisite

`debt--compose-style-env-references` is merged on `main` (`envcfg` speaks Compose `${VAR}` syntax, `check_env_var_names` is gone, and `hostconfig` secret/reference checks are escape-aware).

## Scope & Architecture

### Complete Audit of Repository Config Readers & Writers Today (15 Call Sites Verified in Code)

| # | Module & Function | Files Read / Written Today | Keys Used |
| :--- | :--- | :--- | :--- |
| R1 | `attribution.py` `allow_ai_coauthor()` (85) | `.along/config.json` | `commits.allow_ai_coauthor` (`bool`) |
| R2 | `budget.py` `config_limits()` (66) | `.along/config.json` | `budget.{agents_md_bytes, project_specifics_bytes, issues_md_bytes, constraints_md_bytes, mandatory_session_bytes}` |
| R3 | `entities/decisions.py` `_board_recent_limit()` (276) | `.along/config.json` | `budget.decisions_board_recent` (`int`) |
| R4 | `hooks/config.py` `load_config()` (206) | `.along/config.json` | `hooks.{mode, gates, record_transcript}` |
| R5 | `profiles.py` `load_config_profile()` (74) | `.along/config.json`, then `.along/config.yaml` | `profile` or `hooks.profile` (`strict` \| `standard` \| `light`; `autonomous` ignored in repo config) |
| R6 | `verify.py` `load_scopes()` (87), `load_policy()` (128) | `.along/config.json` | `verify.{tests, reason, tracked_by, checks, scopes}` |
| R7 | `repo.py` `is_intentional_subproject()` (615) | `.along/config.json` | `subproject.intentional` (`bool`) |
| R8 | `along_version_bump.py` `_load_release_config()` (413) | `.along/config.json` | `release.{require_ci, ci_workflow}` |
| R9 | `commands/doctor.py` (771, 845) | `.along/config.json`, `.along/config.yaml` | `verify.scopes`, `profile` (`autonomous` warning) |
| R10 | `diagnostics.py` `ConfigManager.load_config()` (101) | `.along/config.json` | `telemetry_enabled`, `auto_redact_secrets`, `default_transport`, `transports.{file,telegram,webhook}` |
| R11 | `telegram.py` `resolve_settings()` (172) | `.along/config.json` | `transports.telegram.{enabled, chat_id}` (NOTE: `bot_token` is in `REPO_FORBIDDEN_SECURITY_KEYS` and must NOT live as a literal or host-security override in repo config!) |
| R12 | `service_config.py` `_collect_config_layers()` (772) | `along.json`, `along.yaml`, `.along/config.json`, `.along/config.yml`, `.along/config.yaml` | `runtime`, `model`, `effort`, `roles`, `concurrency`, `worktree`, `poll_interval`, `max_command_age`, `conflict_window`, `profile` (also nested under `defaults:`, `orchestration:`, `daemon:`, `service:`), plus `_scan_repo_security_keys` |
| R13 | `commands/config.py` `_load_repo_yaml()` / `_save_repo_yaml()` (198) | writes `.along/config.yaml` | `runtime`, `model`, `effort`, `roles.<role>.{runtime,model,effort}` |
| R14 | `orchestration_profiles.py` (825) | `.along/config.yml`, `.along/config.yaml`, `.along/config.json`, `along.yaml`, `along.json` | `orchestration.default_profile` / `orchestration.profile` |
| R15 | `telemetry/otlp.py` `_read_repo_telemetry_section()` (56) | `.along/config.yaml`, `.along/config.json`, `along.yaml`, `along.json` | `telemetry.{endpoint, traces_endpoint, service_name, timeout, headers, openobserve.*}` |
| R16 | `webdev/config.py` `load_config()` (173) | `.along/webdev.yaml`, then root `along.yaml` (`webdev:`) | `webdev.{defaults, services}` (root `along.yaml` fallback must move to `.along/config.yaml` `webdev:` / `.along/webdev.yaml` so zero `along.yaml` readers remain outside migration!) |

### Target `.along/config.yaml` Schema & Architectural Rules

```yaml
# .along/config.yaml - tracked repository settings for Along.
# Host-only security keys (operators, bot_token, cookie_secret, allowed_chats, write_roots, host, port)
# are forbidden here and belong in ~/.along/config.yaml. A secret-looking key may only hold a
# "${VAR}" reference; its value lives in .along/.env (git-ignored) or in ~/.along/.env.
version: 1

# Operational defaults (rank 3 "repo:.along/config.yaml"; managed by `along config set --scope repo`)
# runtime: claude-code
# model: ""
# effort: ""
# roles:
#   reviewer: { runtime: codex }
# concurrency: 1
# worktree: false

# Gate strictness & runtime hook governance (autonomous profile is env-only, never config)
# profile: standard            # strict | standard | light
# hooks:
#   mode: enforce              # enforce | shadow
#   record_transcript: false
#   gates: {}

# Test verification policy & named scopes
# verify:
#   tests: required            # required | none
#   scopes: {}

# Commit, budget, release, subproject, orchestration, telemetry & feedback overrides
# commits:
#   allow_ai_coauthor: false
# budget: {}
# release:
#   require_ci: false
# subproject:
#   intentional: false
# orchestration: {}
# telemetry:
#   enabled: true
#   auto_redact_secrets: true
# feedback:
#   default_transport: file
#   transports: {}
```

Key design invariants (addressing hidden edge cases upfront):

1. **Shared YAML + Migration Engine (`scripts/alongkit/yamlcfg.py`, REQ-2)**:
   - Extract the common primitives out of `hostconfig.py` into `scripts/alongkit/yamlcfg.py` (used by BOTH `hostconfig.py` and the new `repoconfig.py` - one implementation, zero copy-paste):
     - Cached `(canon_path, mtime_ns, size)` YAML parsing via `ruamel.yaml` (`_parse_yaml_cached`, `_to_plain`, `_deep_merge_dicts`), plus a **zero-import fast path when the file does not exist** (`os.stat` `FileNotFoundError` returns default `RepoConfig(source="absent")` without importing `ruamel.yaml`, keeping hook startup in repos without `.along/config.yaml` at 0 ms overhead!).
     - Secret guard (`check_secrets` covering `SECRET_EXACT_KEYS`, `SECRET_SUFFIXES`, plus `telemetry.openobserve.auth` and literal `Authorization` headers) and the secret extractor (`extract_secrets_to_env(target_env_file)`), which writes values to the `.env` of the same level (host: `~/.along/.env`; repo: `.along/.env`, only after confirming it is git-ignored) and leaves `${NAME}` in the config.
     - Comment-preserving atomic round-trip editor (`edit_yaml_config`) and transactional multi-source legacy migrator (`migrate_legacy_files`). The host migration keeps its backup in `~/.along/.migration-backup/<UTC>/...`. The repo migration writes no backup: its sources are tracked files, so git history is the backup.
   - **Where settings and values live (operator rule, 2026-12-18): one pair of files per level.** `config.yaml` holds settings (nested YAML, may contain `${VAR}`); `.env` holds only the values of those variables. No separate secrets file at any level.

     | Level | Settings | Variable values |
     | :--- | :--- | :--- |
     | Host | `~/.along/config.yaml` | `~/.along/.env` |
     | Repository | `.along/config.yaml` (tracked) | `.along/.env` (git-ignored, optional) |
     | Tests | `tests/along-home/config.yaml` (tracked, feat--repo-test-along-home) | `tests/along-home/.env` (git-ignored) |
     | `along env` / VPS container | environment `config.yaml` (debt--docker-config-and-env-file) | environment `.env` |

     Settings precedence stays as in the ADR (host < repo < host-repo override < env < CLI). Variable precedence: process environment > `.along/.env` > `~/.along/.env` (as in Docker Compose, the shell wins). The repository root `.env` is NOT read by Along any more: it belongs to the project itself (e.g. a web app) and must not leak into Along. A literal secret is allowed only in a git-ignored `.env`, never in a `config.yaml`.
2. **Strict Non-Silent Repo Migration vs Unmigrated Consumer Repo Behavior (REQ-1, REQ-2, REQ-3)**:
   - **Never mutate tracked files silently**: Unlike `load_host_config(migrate=True)`, `repoconfig.load_repo_config(repo_root)` NEVER writes or deletes files on disk during normal commands, hooks, or gates (REQ-3).
   - **What happens in an unmigrated repo that still has `.along/config.json` (or `along.json` / `along.yaml` / `.along/config.yml`) before the operator migrates?**
     - Look carefully at REQ-1 & Acceptance Criteria 1 ("One repo loader; grep shows no reader of `.along/config.json`, `along.json` or `along.yaml` outside the migration code") AND safety for existing released repos whose `.along/config.json` declares `verify: {tests: none}` or `hooks: {mode: shadow}` or `subproject: {intentional: true}`:
     - If `repoconfig` silently ignored an unmigrated `.along/config.json`, hooks in every existing consumer repo would suddenly lose `subproject.intentional`, `verify`, and `hooks.gates` until migration ran! Conversely, if individual modules kept reading `config.json`, REQ-1 would be violated.
     - **Clean resolution**: Only the shared migration/legacy module (`yamlcfg.py`) knows legacy filenames (`LEGACY_REPO_FILES = (".along/config.json", ".along/config.yml", "along.yaml", "along.yml", "along.json")`). When `.along/config.yaml` exists, `repoconfig.load_repo_config()` reads ONLY `.along/config.yaml` (and records a warning if any legacy file still sits alongside it, REQ-2). When `.along/config.yaml` is absent and a legacy file exists, `repoconfig` asks `yamlcfg.read_unmigrated_legacy(repo_root)` in-memory (no disk write!) and attaches a migration warning `"Legacy repo config '<rel>' is deprecated; run 'along config migrate --scope repo' (or 'along doctor --fix') and commit '.along/config.yaml'."` Every consumer module (R1-R16) calls ONLY `repoconfig.load_repo_config(repo_root)` - zero legacy filenames exist anywhere outside the shared migration module!
3. **Security Boundary Enforcement in `.along/config.yaml` (REQ-4)**:
   - Refuse / strip with security warning ALL `service_config.REPO_FORBIDDEN_SECURITY_KEYS` (`operators`, `cookie_secret`, `session_secret`, `bot_token`, `allowed_chats`, `allowed_users`, `chat_id`, `chat_ids`, `telegram_id`, `telegram_ids`, `discord_id`, `discord_ids`, `public_url`, `trusted_proxy`, `allow_insecure_bind`, `host`, `port`), PLUS host-only containment escalation keys (`containment.write_roots` / `write_roots`, per `feat--multi-root-workspace-and-containment` anti-self-escalation invariant!) and `profile: autonomous` (`PROTOCOL.md` line 58).
   - Note on `telegram.py` / `diagnostics.py` (R10/R11): previously they read `transports.telegram.{bot_token, chat_id}` from `.along/config.json`! Under REQ-4, `bot_token` and `chat_id` in `REPO_FORBIDDEN_SECURITY_KEYS` are host-only (or env-sourced), while non-secret feedback transport toggles (`feedback.default_transport`, `feedback.transports.file`, `feedback.transports.webhook.url` with Compose `${VAR}` interpolation) remain valid in `.along/config.yaml` (and `validate_repo_config` / `along doctor` flags any forbidden security key in `.along/config.yaml` as `[FAIL]`).
4. **Commented YAML Seeding in `along init` (`REQ-5`)**:
   - Add `config/along-repo-config.schema.json` and `config/along-repo-config.example.yaml` (minimal, clean commented template).
   - In `scripts/along_init.py` (`scaffold_state_dir`), create `.along/config.yaml` from `along-repo-config.example.yaml` on fresh non-nested root initializations (`write_if_missing`, never overwriting an existing `.along/config.yaml`, and leaving unmigrated `.along/config.json` on re-init to `migrate_protocol.py` / `along config migrate --scope repo`).

## Steps

### Step 1: Extract shared `yamlcfg` engine and build `repoconfig` + JSON Schema (REQ-1, REQ-2, REQ-4, REQ-5)
- **Files**: `scripts/alongkit/yamlcfg.py` (new), `scripts/alongkit/hostconfig.py` (refactored onto `yamlcfg`), `scripts/alongkit/repoconfig.py` (new), `config/along-repo-config.schema.json` (new), `config/along-repo-config.example.yaml` (new), `tests/test_repoconfig.py` (new).
- Move shared mtime-cached YAML parser, plain-dict converter, deep merge, Compose secret checker, `.env` secret extractor, round-trip atomic editor, and backup+migration writer from `hostconfig.py` into `yamlcfg.py`; keep all public symbols in `hostconfig.py` intact so `tests/test_hostconfig*.py` pass unchanged.
- Implement `repoconfig.py`:
  - `REPO_CONFIG_NAME = "config.yaml"`, `RepoConfigError`, `@dataclass(frozen=True) RepoConfig` (`path`, `raw`, `operational`, `roles`, `profile`, `hooks`, `verify`, `commits`, `budget`, `release`, `subproject`, `orchestration`, `telemetry`, `feedback`, `webdev`, `legacy`, `warnings`, `security_violations`, `source: Literal["yaml", "legacy-unmigrated", "absent"]`).
  - Fast `os.stat` absence check (zero `ruamel.yaml` import when no config file exists).
  - `check_secrets` (before interpolation) + `REPO_FORBIDDEN_SECURITY_KEYS` & `write_roots` / `profile: autonomous` boundary check + `envcfg.interpolate_data` (preserving `("webdev", "services", "*", "env")`).
  - `validate_repo_config(raw) -> List[str]` verified against every top-level key in `config/along-repo-config.schema.json`.
  - `edit_repo_config(repo_root, mutator) -> str` for comment-preserving atomic updates.

### Step 2: Shared repo migration (`along config migrate --scope repo|host|all` and `along doctor --fix`) (REQ-2, REQ-3)
- **Files**: `scripts/alongkit/yamlcfg.py`, `scripts/alongkit/repoconfig.py`, `scripts/alongkit/commands/config.py`, `scripts/alongkit/commands/doctor.py`, `scripts/migrate_protocol.py`, `tests/test_repoconfig_migration.py` (new).
- Implement `migrate_repo_config(repo_root, *, dry_run=False, now=None) -> MigrationResult`:
  - Discovers legacy repo sources in precedence order: `along.json`, `along.yaml` / `along.yml`, `.along/config.json`, `.along/config.yml` (merging lowest-to-highest when multiple legacy files existed, matching `service_config`'s old rank-3 merge order!).
  - If `.along/config.yaml` already exists alongside any legacy file(s): returns `status="stale-legacy"` without overwriting `.along/config.yaml`, naming the stale file(s) for `along doctor` to warn on.
  - Maps legacy flat keys cleanly (`telemetry_enabled` -> `telemetry.enabled`, `auto_redact_secrets` -> `telemetry.auto_redact_secrets`, `default_transport` / `transports` -> `feedback.*`, `orchestrator` -> `orchestration`, operational/hooks/verify/commits/budget/release/subproject/webdev kept at their canonical keys, unknown keys under `legacy.*` with warning; forbidden security keys stripped with explicit warning and backed up).
  - Literal secrets in a legacy repo file: the value moves to the repo values file `.along/.env` through the same `extract_secrets_to_env` helper as the host migration (the migration first ensures `.along/.env` is git-ignored, and refuses to write it otherwise), `.along/config.yaml` gets `${NAME}`, and the output tells the operator that other clones need `NAME` in their own `.along/.env` or `~/.along/.env`. (Forbidden host-only keys are still stripped with a warning, see invariant 3.)
  - Writes `.along/config.yaml` with example header comments and removes the migrated legacy JSON/YAML file(s) so `git status` shows the clean tracked replacement for operator review and commit (REQ-3). No backup copy inside the repo: the removed files stay in git history.
- Extend `along config migrate` (`commands/config.py`) with `--scope {host,repo,all}` (default `host` when outside an installed repo, `all` or explicit `--scope repo` inside one; keep existing `along config migrate` host CLI tests compatible!) and `--dry-run`.
- Wire `along doctor` (`commands/doctor.py`) to report:
  - `[WARN]` when unmigrated legacy repo config exists or stale legacy file coexists with `.along/config.yaml`;
  - `[FAIL]` on literal secrets, schema validation errors, or `REPO_FORBIDDEN_SECURITY_KEYS` / `write_roots` in `.along/config.yaml`;
  - Run `migrate_repo_config(repo_root)` when `along doctor --fix` is invoked (never during plain `along doctor` or runtime hooks!).
  - Also hook `migrate_repo_config` into `migrate_protocol.py --apply` so `along init` / `along update` explicit migrations convert legacy `.along/config.json` cleanly.

### Step 3: Switch all 16 readers/writers + `along init` YAML scaffolding (REQ-1, REQ-5)
- **Files**: `scripts/alongkit/attribution.py`, `scripts/alongkit/budget.py`, `scripts/alongkit/entities/decisions.py`, `scripts/alongkit/hooks/config.py`, `scripts/alongkit/profiles.py`, `scripts/alongkit/verify.py`, `scripts/alongkit/repo.py`, `scripts/along_version_bump.py`, `scripts/alongkit/commands/doctor.py`, `scripts/alongkit/diagnostics.py`, `scripts/alongkit/telegram.py`, `scripts/alongkit/service_config.py`, `scripts/alongkit/commands/config.py`, `scripts/alongkit/orchestration_profiles.py`, `scripts/alongkit/telemetry/otlp.py`, `scripts/alongkit/webdev/config.py`, `scripts/along_init.py`, `scripts/along_hook.py`, `scripts/alongkit/gates.py`, `scripts/alongkit/lifecycle.py`.
- Replace every direct reader of `.along/config.json`, `.along/config.yml`, `along.yaml`, and `along.json` (R1-R16) with `repoconfig.load_repo_config(repo_root)`.
- Replace `commands/config.py` `_load_repo_yaml` / `_save_repo_yaml` with `repoconfig.edit_repo_config(repo_root, ...)` so `along config set --scope repo`, hook modes, and verify policy all read and write `.along/config.yaml` with comment preservation.
- Update error messages in `gates.py`, `lifecycle.py`, `along_hook.py`, and `doctor.py` that say `.along/config.json` to say `.along/config.yaml`.
- Update `along_init.py` (`scaffold_state_dir`) to seed `.along/config.yaml` from `config/along-repo-config.example.yaml` on non-nested root initializations, and make sure `.along/.env` is git-ignored (add the entry to `.along/.gitignore` or the repo `.gitignore` when missing). No migration backup is written in the repo.
- `scripts/alongkit/envcfg.py` `load_dotenv_vars` (~56-75): stop reading the repository root `.env`; read only `.along/.env` and then the host `~/.along/.env` (lower precedence); process environment wins over both. Callers `service_config.py` (~233) and `webdev/config.py` (~20) follow automatically; add a test that a variable present only in the root `.env` is not seen.
- `along doctor`: `[FAIL]` if `.along/.env` exists and is tracked or not ignored by git.
- Update existing tests that seed `.along/config.json` / `along.yaml` to seed `.along/config.yaml` (keeping dedicated legacy-migration & unmigrated-fallback tests in `tests/test_repoconfig_migration.py`).

### Step 4: Docs, ADR, and verification on a repository with a released `.along/config.json` (Acceptance Criteria 4)
- **Files**: `docs/topic--setup-and-workflow.md`, `docs/topic--cli-reference.md`, `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--vps-service-and-access.md`, `docs/topic--webdev-verification.md`, `skills/along-init/SKILL.md`, `skills/along-feedback/SKILL.md`, `CHANGELOG.md`, `.along/DECISIONS/`.
- Record an ADR via `/along-decision-sync`: "Repository settings live in `.along/config.yaml`; host and repo share one YAML/migration engine".
- Update `docs/topic--*.md` and `skills/*/SKILL.md` references from `.along/config.json` / `along.yaml` to `.along/config.yaml`; run `along kb-sync`.
- Verify migration on a realistic fixture / clone carrying a released multi-section `.along/config.json` (`commits`, `hooks`, `verify`, `budget`, `release`, `subproject`): run `along config migrate --scope repo`, inspect `git status` and `.along/config.yaml` comments/values, check that nothing new is tracked under `.along/` besides `config.yaml` (a git-ignored `.along/.env` only when the legacy file held a literal secret; no backup), and verify rerun is a no-op.

## Verified call sites and corrections (2026-12-18)

Checked against the tree at commit 7a9d57ab. Where the audit table above disagrees, this list wins.

- R1 `attribution.py` `allow_ai_coauthor(repo_root)` line 85 (path built at 89). Correct.
- R2 `budget.py` `config_limits(repo_root)` line 66 (path at 70). Correct.
- R3 STALE NAME: the function is `entities/decisions.py` `decisions_board_recent(repo_root) -> int` at line 271 (path at 276), not `_board_recent_limit`.
- R4 `hooks/config.py` `load_config(repo_root=None) -> HooksConfig` at line 186 (path at 207), not 206.
- R5 `profiles.py` `load_config_profile(repo_root=None)` line 74 (json at 84, yaml at 104). Correct.
- R6 `verify.py` `load_scopes` 87, `load_policy` 128; also user-facing text `.along/config.json` at lines 4, 162, 242.
- R7 `repo.py` `is_intentional_subproject(context_dir)` line 614 (open at 617).
- R8 STALE NAME: there is no `_load_release_config`; the reader is inline in `along_version_bump.py` `check_ci_precondition(repo_root, head_sha=None, skip_ci=False, skip_reason=None)` at line 404 (path at 413). Extract nothing new; replace lines 413-4xx with `repoconfig.load_repo_config(repo_root).release`.
- R9 `commands/doctor.py`: verify.scopes check at 816-826, autonomous-profile warning at 891, subproject hint text at 708 (not 771/845).
- R10 `diagnostics.py` `ConfigManager.load_config` at line 77 (repo path at 101), not 101.
- R11 `telegram.py` `resolve_settings` at line 142 (repo path at 172), not 172.
- R12 `service_config.py` `_collect_config_layers` at line 707 (repo candidates 768-776, interpolation 787), `_scan_repo_security_keys` 269, `load_dotenv_vars` caller 233.
- R13 `commands/config.py` `_load_repo_yaml` 198, `_save_repo_yaml` 215, `_handle_migrate` 484, parser `migrate` subcommand 62-63.
- R14 `orchestration_profiles.py` candidates 822-828. Correct.
- R15 `telemetry/otlp.py` `_read_repo_telemetry_section` 56 (candidates 61-62). Correct.
- R16 `webdev/config.py` `load_config` 156 (root `along.yaml` at 173-176, `ALONG_CONFIG_FILENAME` 13). Correct.
- Error/help texts naming `.along/config.json`: `gates.py` 116, 140, 178, 400; `lifecycle.py` 248; `along_hook.py` 229; `attribution.py` 20, 86; `budget.py` 67; `hooks/config.py` 35; `profiles.py` 11, 75; `service_config.py` 6; `entities/decisions.py` 266.
- `envcfg.load_dotenv_vars` (line 56): today reads `<root>/.env` (line 74) then `<root>/.along/.env` (75), then `extra_dirs`; it does NOT read the host `.env`. New body (exact): `merged = parse_env_file(os.path.join(repo.global_along_dir(), ".env"))` (lowest), then `<root>/.along/.env`, then `extra_dirs` in the existing order. `<root>` stays in `base_canon_dirs` so an `extra_dirs` entry equal to the repo root is still skipped (root `.env` never read). `load_env_vars` (95) is unchanged apart from its docstring. Docstrings of both functions list the new precedence.
- Host dir helper: `repo.global_along_dir()` (repo.py:67, honours `ALONG_HOME`).
- Shared helpers to move from `hostconfig.py` into `yamlcfg.py`: `MigrationResult` 215, `_to_plain` 226, `_deep_merge_dicts` 237, `check_secrets` 257, `_parse_yaml_cached` 667, `_extract_legacy_secrets_to_env` 916 (renamed `extract_secrets_to_env`), `edit_host_config` 1267 core (generic `edit_yaml_config(path, mutator)`). `hostconfig.py` re-exports every moved public name and keeps thin private aliases (`_to_plain = yamlcfg.to_plain`, etc.) so `tests/test_hostconfig*.py` pass unchanged.
- Git-ignore of `.along/.env`: this repo's `.gitignore` line 8 (`.env`) already ignores it. Add `yamlcfg.ensure_env_ignored(repo_root) -> bool`: runs `git -C <root> check-ignore -q .along/.env`; on exit 1 appends the line `.env` to `<root>/.along/.gitignore` (create the file if absent, append only if no line equals `.env`), re-checks, returns True when ignored. `along_init.scaffold_state_dir` (along_init.py:219) and `migrate_repo_config` call it; outside a git work tree it returns True (nothing to track).

## Tests (hermetic: `tmp_path` repos created with `git init` inside the temp dir, `ALONG_HOME` set to a second temp dir via `monkeypatch.setenv`; never the real `~/.along` or this repo's `.along/`)

`tests/test_repoconfig.py` (new):
- `test_absent_config_fast_path`: no `.along/config.yaml`, no legacy file -> `RepoConfig.source == "absent"`, `warnings == []`; after `monkeypatch.setattr(yamlcfg, "_yaml_imported", False)` the call leaves `yamlcfg._yaml_imported is False` (module flag set to True by the single function that imports ruamel, `yamlcfg._require_yaml()`).
- `test_reads_yaml_sections`: yaml with `hooks.mode: shadow`, `verify.tests: none`, `subproject.intentional: true`, `commits.allow_ai_coauthor: true` -> fields populated.
- `test_unmigrated_legacy_json_read_in_memory`: only `.along/config.json` -> `source == "legacy-unmigrated"`, values visible, warning text starts with `Legacy repo config '.along/config.json' is deprecated`, and the file tree is unchanged (no `.along/config.yaml` written).
- `test_stale_legacy_alongside_yaml_warns`: both present -> yaml values win, warning names the legacy file.
- `test_forbidden_security_keys_refused`: `bot_token`, `operators`, `write_roots`, `profile: autonomous` each produce an entry in `security_violations` and are absent from the effective sections.
- `test_literal_secret_refused_reference_accepted`: `telemetry.openobserve.auth: "abc"` -> violation; `"${OO_AUTH}"` -> accepted and interpolated from `.along/.env`.
- `test_variable_precedence`: same var in process env, `.along/.env`, `$ALONG_HOME/.env` and root `.env` -> process env wins; without it `.along/.env`; without that host; root `.env` alone -> not seen.
- `test_webdev_services_env_preserved`: `webdev.services.api.env.X: "${Y}"` kept literal.
- `test_validate_repo_config_schema`: unknown top-level key -> one error; every key of the example yaml validates.
- `test_edit_repo_config_preserves_comments`: `edit_repo_config(root, mutator)` setting `runtime: codex` keeps the header comment.

`tests/test_repoconfig_migration.py` (new):
- `test_migrate_fresh_repo_noop`: no legacy -> `status == "noop"`, nothing written.
- `test_migrate_released_json`: multi-section `.along/config.json` (`commits`, `hooks`, `verify`, `budget`, `release`, `subproject`) -> `.along/config.yaml` with same values and the example header comment, legacy file removed, no `.migration-backup` dir inside the repo.
- `test_migrate_flat_feedback_keys`: `telemetry_enabled`, `auto_redact_secrets`, `default_transport`, `transports` mapped to `telemetry.*` / `feedback.*`.
- `test_migrate_merge_order`: `along.json` + `along.yaml` + `.along/config.json` with conflicting `runtime` -> `.along/config.json` wins.
- `test_migrate_both_present_stale_legacy`: returns `status == "stale-legacy"`, `.along/config.yaml` byte-identical.
- `test_migrate_rerun_noop`: second run `status == "noop"`.
- `test_migrate_literal_secret_to_along_env`: legacy `transports.webhook.token: "lit"` -> `.along/.env` holds it, config has `${...}`, `git check-ignore .along/.env` exit 0.
- `test_migrate_refuses_when_env_not_ignorable`: `.along/.gitignore` contains `!.env` -> migration raises `RepoConfigError` and writes nothing.
- `test_migrate_strips_forbidden_keys_with_warning`.
- `test_dry_run_writes_nothing`.
- `test_config_migrate_cli_scope_repo` and `test_config_migrate_cli_default_scope_host_json_unchanged` (via `commands.config` handler, `capsys`).

Existing tests that seed `.along/config.json` switch to `.along/config.yaml`; find them with `git grep -l "config.json" tests/` and change only the seeding lines.

## Commands (in order)

```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_repoconfig.py tests/test_repoconfig_migration.py -q
# expect: all pass
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hostconfig.py tests/test_hostconfig_migration.py tests/test_config_cli.py -q
# expect: all pass, hostconfig tests unchanged
ALONG_TEST_MODE=affected python .along/scripts/test.py $(git grep -l -e "config.json" -e "along.yaml" -- tests/) -q
# expect: all pass
git grep -n -e '"config.json"' -e '"config.yml"' -e '"along.json"' -e '"along.yaml"' -- scripts/
# expect: hits only in scripts/alongkit/yamlcfg.py (LEGACY_REPO_FILES), scripts/alongkit/hostconfig.py (host legacy json), scripts/migrate_protocol.py
python scripts/along_kb_sync.py --check
# expect: exit 0
along lint scripts config docs skills tests
# expect: exit 0
along sanitize
# expect: no findings
python .along/scripts/test.py -q
# expect: green (full suite last, never the only check)
```

## Definition of done
- [x] AC1 "One repo loader; grep shows no reader of `.along/config.json`, `along.json` or `along.yaml` outside the migration code": the `git grep` above matches only migration modules; R1-R16 call `repoconfig.load_repo_config`.
- [x] AC2 "One migration module serves host and repo; hermetic tests (fresh, released JSON, both present, rerun no-op)": `yamlcfg.py` used by `hostconfig.py` and `repoconfig.py`; `test_migrate_fresh_repo_noop`, `test_migrate_released_json`, `test_migrate_both_present_stale_legacy`, `test_migrate_rerun_noop` pass.
- [x] AC3 "`along config set --scope repo`, hook modes and verify policy read and write the same file": `commands/config.py` uses `repoconfig.edit_repo_config`; `hooks/config.load_config` and `verify.load_policy` read `.along/config.yaml`; `test_edit_repo_config_preserves_comments` and `test_reads_yaml_sections` pass.
- [x] AC4 "Migration checked on a repository that has a released `.along/config.json`": Step 4 run on a temp clone of a repo carrying a released `.along/config.json` (or the `test_migrate_released_json` fixture when no such clone is available), `git status` shows only `.along/config.yaml` added and the legacy file deleted; rerun no-op. Result recorded in the wrap summary.
- [x] AC5 "Automated tests passing": commands above all green.

## Decisions taken
- D1 Repo values file: `.along/.env` (git-ignored), per the operator rule of 2026-12-18 (one `config.yaml` + `.env` pair per level). The "Review revision (2026-12-17)" note below that says "No `.along/.env`" is SUPERSEDED by the body and by that rule; the executor follows the body.
- D2 `along config migrate` without `--scope`: `host` (exact current JSON output keys kept); `--scope repo` and `--scope all` are opt-in. (default, operator may override)
- D3 Variable precedence: process env > `extra_dirs` `.env` (config-file directory) > `.along/.env` > `~/.along/.env`; root `<repo>/.env` never read. `extra_dirs` stays as today because removing it is outside this ticket. (default, operator may override)
- D4 `.along/.env` ignore entry goes into `.along/.gitignore` (not the root `.gitignore`), only when `git check-ignore` says it is not already ignored. (default, operator may override)
- D5 `along doctor --fix` runs `migrate_repo_config` only inside an Along-initialized repo and prints the `MigrationResult` lines; plain `along doctor` and hooks never write. (default, operator may override)
- D6 Root `.env` variable referenced by `.along/config.yaml`: doctor prints `[WARN] <VAR> is defined only in <repo>/.env, which Along no longer reads; move it to .along/.env`. (default, operator may override)

## Do not
- Do not write or delete files from `repoconfig.load_repo_config` or from any hook/gate path.
- Do not change `.along/config.json` handling in Orders 9-12 files beyond the reader switch listed here (their own plans rebase on this one).
- Do not change the Compose interpolation rules (Order 7 owns `envcfg` parsing); here only `load_dotenv_vars` precedence changes.
- Do not add a migration backup inside the repository; git history is the backup.
- Do not commit `.along/.env` or any literal secret; do not edit ADRs by hand (record the new ADR via `/along-decision-sync`).
- Do not hand-edit projections (`ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md`, `docs/INDEX.md`).
- Do not edit unrelated tests to make them pass; existing tests change only their config seeding.
- Do not touch the real `~/.along` in tests.

## Verification Plan
- See "Commands (in order)" above.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 single `.along/config.yaml` loader used by every repo config reader | 1, 3 |
| REQ-2 idempotent conversion of `.along/config.json`, `along.json`, `along.yaml` via one shared host/repo migration module + doctor warning when both exist | 1, 2 |
| REQ-3 explicit tracked repo migration (`along config migrate --scope repo`, `along doctor --fix`), never silent in hooks/gates | 1, 2 |
| REQ-4 refuse `REPO_FORBIDDEN_SECURITY_KEYS` (+ `write_roots`, `profile: autonomous`) and use Compose `${VAR}` syntax | 1, 2 |
| REQ-5 JSON schema covers `.along/config.yaml`; `along init` creates YAML for new repos | 1, 3, 4 |

## Risks & Edge Cases
- **Hook startup latency**: `along_hook.py` calls `hooks.config.load_config` and `profiles.load_config_profile` on every tool call. `repoconfig.load_repo_config` checks `os.stat` first and skips importing `ruamel.yaml` completely when `.along/config.yaml` (and legacy files) are absent, and caches parsed dicts by `(path, mtime_ns, size)` when present.
- **A legacy repo file that held a literal secret**: the secret was already in git history before the migration; the migration moves the value to the git-ignored `.along/.env`, and doctor advises rotating it. The migration never writes `.along/.env` unless git ignores it, so `[gate: no-tracked-secrets]` cannot be tripped.
- **Dropping the root `.env`**: a repository that relied on Along reading its root `.env` loses those variables; doctor warns when the root `.env` defines a variable that a `${VAR}` in `.along/config.yaml` references, with the hint to move it to `.along/.env`.
- **Overlap with `debt--issues-md-budget-overflow`**: that issue lands first and adds no config key, so R2 (`budget.py`) is a plain reader switch here.
- **Backward compatibility of `along config migrate` (no `--scope` flag)**: Existing tests in `tests/test_config_cli.py` invoke `along config migrate` expecting host migration JSON output; keep `--scope host` as default (or preserve exact JSON keys when `--scope` is omitted) while supporting `--scope repo` and `--scope all`.

## Revision 2 (2026-12-17T17:08:41Z, along plan revise)

Reason: operator review: no .along/.env, secrets only on host, no in-repo backup

## Review revision (2026-12-17)

Changes made in the body above after operator review (the first bullet is SUPERSEDED by the operator rule of 2026-12-18 and by the body: repo values live in git-ignored `.along/.env`; see Decisions taken D1):
- (superseded) No `.along/.env`: settings and secret values live on the host (`~/.along/config.yaml`, `~/.along/.env`). A literal secret found in a legacy repo file moves to `~/.along/.env` via the host extractor; the repo config keeps `${NAME}`. The only repo-local `.env` is the test config one (`feat--repo-test-along-home`), out of scope here.
- No repo migration backup inside the repository: the sources are tracked, git history is the backup. No new ignore entries.
- Commit per step; R2 (`budget.py`) is a plain reader switch because `debt--issues-md-budget-overflow` lands first without a config key.
