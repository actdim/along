---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: unified-repo-config-yaml
agent: antigravity
branch: main
commit: 54fb8f8f
summary: Consolidated repository config into .along/config.yaml via shared alongkit.yamlcfg engine and alongkit.repoconfig, added schema/example and explicit migration (along config migrate --scope repo|all, along doctor --fix, migrate_protocol Step 18, no in-repo backup), dropped root .env reading in envcfg.load_dotenv_vars, switched all 16 readers/writers and along init, updated docs/skills/CHANGELOG/tests, and verified AC4 migration on a throwaway released config.json repo (D .along/config.json, ?? .along/config.yaml, no backup, rerun noop).
issues_advanced: []
issues_completed: [debt--unified-repo-config-yaml]
decisions: [ADR-2026-12-19--unified-repo-config-yaml]
files: [.along/ISSUES/debt--unified-repo-config-yaml.md, .along/ISSUES/debt--unified-repo-config-yaml/plan.md, CHANGELOG.md, config/along-repo-config.example.yaml, config/along-repo-config.schema.json, docs/topic--cli-reference.md, docs/topic--declarative-gates-and-traceability.md, docs/topic--migrations.md, docs/topic--multi-runtime-orchestration.md, docs/topic--runtime-hooks-and-gates.md, docs/topic--setup-and-workflow.md, docs/topic--skills-reference.md, docs/topic--vps-service-and-access.md, docs/topic--webdev-verification.md, scripts/along_hook.py, scripts/along_init.py, scripts/along_version_bump.py, scripts/alongkit/attribution.py, scripts/alongkit/budget.py, scripts/alongkit/commands/config.py, scripts/alongkit/commands/doctor.py, scripts/alongkit/diagnostics.py, scripts/alongkit/entities/decisions.py, scripts/alongkit/envcfg.py, scripts/alongkit/gates.py, scripts/alongkit/hooks/config.py, scripts/alongkit/hostconfig.py, scripts/alongkit/lifecycle.py, scripts/alongkit/orchestration_profiles.py, scripts/alongkit/profiles.py, scripts/alongkit/repo.py, scripts/alongkit/repoconfig.py, scripts/alongkit/service_config.py, scripts/alongkit/telegram.py, scripts/alongkit/telemetry/otlp.py, scripts/alongkit/verify.py, scripts/alongkit/webdev/config.py, scripts/alongkit/yamlcfg.py, scripts/migrate_protocol.py, skills/along-feedback/SKILL.md, skills/along-init/SKILL.md, skills/along-init/protocol-reference.md, skills/along-test/SKILL.md, skills/along-version-bump/SKILL.md, tests/test_ai_coauthor_attribution.py, tests/test_autonomous_gate_profile.py, tests/test_config_cli.py, tests/test_context_budget.py, tests/test_diagnostics_profiles.py, tests/test_gate_profiles.py, tests/test_issue_verify_policy.py, tests/test_lifecycle_wrap.py, tests/test_modular_decisions.py, tests/test_orchestration_profiles.py, tests/test_orchestrator.py, tests/test_pipeline_orchestrator.py, tests/test_profiles.py, tests/test_release_ci_check.py, tests/test_repoconfig.py, tests/test_repoconfig_migration.py, tests/test_scaffold_profiles.py, tests/test_session_hierarchy.py, tests/test_subproject_model.py, tests/test_telegram.py, tests/test_telemetry_otlp.py, tests/test_verify_policy.py, tests/test_webdev_services.py, tests/test_wrap_atomicity.py]
---

# Session: Unified repo config yaml

## Summary
Consolidated repository config into .along/config.yaml via shared alongkit.yamlcfg engine and alongkit.repoconfig, added schema/example and explicit migration (along config migrate --scope repo|all, along doctor --fix, migrate_protocol Step 18, no in-repo backup), dropped root .env reading in envcfg.load_dotenv_vars, switched all 16 readers/writers and along init, updated docs/skills/CHANGELOG/tests, and verified AC4 migration on a throwaway released config.json repo (D .along/config.json, ?? .along/config.yaml, no backup, rerun noop).

## Decisions
- [ADR-2026-12-19--unified-repo-config-yaml]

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

#### Execution Trace: unified-repo-config-yaml
- 2026-12-18T23:25:17Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-18T23:27:12Z denied [team_step_active] write_file: along-team Step Violation [gate: team-step-active]: 'unified-repo-config-yaml' runs the along-team step loop, but no step is in progress, so 'config/along-re... (x2)
- 2026-12-18T23:27:13Z denied [team_step_active] write_file: along-team Step Violation [gate: team-step-active]: 'unified-repo-config-yaml' runs the along-team step loop, but no step is in progress, so 'scripts/alongki...
- 2026-12-18T23:27:17Z step 1: pending -> in-progress
- 2026-12-18T23:27:54Z resolved denial d-5b9f27 [team_step_active] by retry
- 2026-12-18T23:27:54Z edit config/along-repo-config.schema.json
- 2026-12-18T23:27:55Z resolved denial d-d4f156 [team_step_active] by retry
- 2026-12-18T23:27:55Z edit config/along-repo-config.example.yaml
- 2026-12-18T23:27:56Z resolved denial d-cdd365 [team_step_active] by retry
- 2026-12-18T23:27:56Z edit scripts/alongkit/yamlcfg.py
- 2026-12-18T23:28:42Z edit scripts/alongkit/repoconfig.py
- 2026-12-18T23:28:44Z edit scripts/alongkit/hostconfig.py
- 2026-12-18T23:29:00Z edit scripts/alongkit/envcfg.py
- 2026-12-18T23:29:23Z edit tests/test_repoconfig.py (x2)
- 2026-12-18T23:29:37Z step 1: in-progress -> done
- 2026-12-18T23:29:42Z step 2: pending -> in-progress
- 2026-12-18T23:30:24Z edit scripts/alongkit/commands/config.py
- 2026-12-18T23:30:25Z edit scripts/alongkit/commands/doctor.py
- 2026-12-18T23:30:26Z edit scripts/migrate_protocol.py
- 2026-12-18T23:30:27Z edit tests/test_repoconfig_migration.py
- 2026-12-18T23:30:41Z step 2: in-progress -> done
- 2026-12-18T23:30:46Z step 3: pending -> in-progress
- 2026-12-18T23:31:42Z edit scripts/alongkit/attribution.py
- 2026-12-18T23:31:43Z edit scripts/alongkit/budget.py
- 2026-12-18T23:31:44Z edit scripts/alongkit/entities/decisions.py
- 2026-12-18T23:31:46Z edit scripts/alongkit/hooks/config.py
- 2026-12-18T23:31:47Z edit scripts/alongkit/profiles.py
- 2026-12-18T23:31:48Z edit scripts/alongkit/verify.py
- 2026-12-18T23:31:49Z edit scripts/alongkit/repo.py
- 2026-12-18T23:31:50Z edit scripts/along_version_bump.py
- 2026-12-18T23:32:12Z edit scripts/alongkit/commands/doctor.py
- 2026-12-18T23:32:14Z edit scripts/alongkit/diagnostics.py
- 2026-12-18T23:32:15Z edit scripts/alongkit/telegram.py
- 2026-12-18T23:32:16Z edit scripts/alongkit/service_config.py
- 2026-12-18T23:32:17Z edit scripts/alongkit/commands/config.py
- 2026-12-18T23:32:18Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-18T23:32:29Z edit scripts/alongkit/telemetry/otlp.py
- 2026-12-18T23:32:30Z edit scripts/alongkit/webdev/config.py
- 2026-12-18T23:32:31Z edit scripts/along_init.py
- 2026-12-18T23:32:32Z edit scripts/along_hook.py
- 2026-12-18T23:32:33Z edit scripts/alongkit/gates.py
- 2026-12-18T23:32:34Z edit scripts/alongkit/lifecycle.py
- 2026-12-18T23:37:18Z edit scripts/alongkit/commands/config.py
- 2026-12-18T23:37:19Z edit tests/test_config_cli.py
- 2026-12-18T23:37:20Z edit tests/test_telegram.py
- 2026-12-18T23:37:21Z edit tests/test_telemetry_otlp.py
- 2026-12-18T23:37:45Z edit tests/test_ai_coauthor_attribution.py
- 2026-12-18T23:37:46Z edit tests/test_autonomous_gate_profile.py
- 2026-12-18T23:37:48Z edit tests/test_context_budget.py
- 2026-12-18T23:37:49Z edit tests/test_diagnostics_profiles.py
- 2026-12-18T23:37:50Z edit tests/test_gate_profiles.py
- 2026-12-18T23:37:51Z edit tests/test_issue_verify_policy.py
- 2026-12-18T23:38:01Z edit tests/test_lifecycle_wrap.py
- 2026-12-18T23:38:02Z edit tests/test_modular_decisions.py
- 2026-12-18T23:38:03Z edit tests/test_orchestrator.py
- 2026-12-18T23:38:05Z edit tests/test_profiles.py
- 2026-12-18T23:38:06Z edit tests/test_release_ci_check.py
- 2026-12-18T23:38:07Z edit tests/test_scaffold_profiles.py
- 2026-12-18T23:38:08Z edit tests/test_session_hierarchy.py
- 2026-12-18T23:38:09Z edit tests/test_subproject_model.py
- 2026-12-18T23:38:10Z edit tests/test_verify_policy.py
- 2026-12-18T23:38:11Z edit tests/test_wrap_atomicity.py
- 2026-12-18T23:38:19Z edit tests/test_repoconfig_migration.py
- 2026-12-18T23:41:37Z edit tests/test_ai_coauthor_attribution.py
- 2026-12-18T23:42:01Z step 3: in-progress -> done
- 2026-12-18T23:42:12Z step 4: pending -> in-progress
- 2026-12-18T23:42:52Z edit docs/topic--cli-reference.md
- 2026-12-18T23:42:53Z edit docs/topic--setup-and-workflow.md
- 2026-12-18T23:42:54Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-18T23:42:55Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-18T23:42:56Z edit docs/topic--vps-service-and-access.md
- 2026-12-18T23:42:58Z edit docs/topic--declarative-gates-and-traceability.md
- 2026-12-18T23:42:59Z edit docs/topic--webdev-verification.md
- 2026-12-18T23:43:10Z edit skills/along-init/SKILL.md
- 2026-12-18T23:43:11Z edit skills/along-feedback/SKILL.md
- 2026-12-18T23:43:13Z edit skills/along-init/protocol-reference.md
- 2026-12-18T23:43:14Z edit skills/along-test/SKILL.md
- 2026-12-18T23:43:15Z edit skills/along-version-bump/SKILL.md
- 2026-12-18T23:43:16Z edit CHANGELOG.md
- 2026-12-18T23:43:26Z edit docs/topic--setup-and-workflow.md
- 2026-12-18T23:44:27Z edit docs/topic--migrations.md
- 2026-12-18T23:44:28Z edit docs/topic--skills-reference.md
- 2026-12-18T23:45:11Z edit .along/ISSUES/debt--unified-repo-config-yaml.md
- 2026-12-18T23:45:13Z step 4: in-progress -> done
- 2026-12-18T23:45:38Z step 1: done -> passed
- 2026-12-18T23:45:43Z step 2: done -> passed
- 2026-12-18T23:45:48Z step 3: done -> passed
- 2026-12-18T23:45:53Z step 4: done -> passed
- 2026-12-18T23:46:08Z edit .along/ISSUES/debt--unified-repo-config-yaml/plan.md
- 2026-12-18T23:49:31Z test FAIL (Wrap Quality Gate)
- 2026-12-18T23:51:10Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'unified-repo-config-yaml' runs the along-team step loop, but no step is in progress, so 'scripts/alongki... (x2)
- 2026-12-18T23:51:12Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'unified-repo-config-yaml' runs the along-team step loop, but no step is in progress, so 'tests/test_repo... (x2)
- 2026-12-18T23:51:12Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'unified-repo-config-yaml' runs the along-team step loop, but no step is in progress, so 'tests/test_pipe...
- 2026-12-18T23:51:13Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'unified-repo-config-yaml' runs the along-team step loop, but no step is in progress, so 'tests/test_orch...
- 2026-12-18T23:51:13Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'unified-repo-config-yaml' runs the along-team step loop, but no step is in progress, so 'tests/test_webd...
- 2026-12-18T23:51:26Z step 4: passed -> in-progress
- 2026-12-18T23:51:41Z resolved denial d-2b999c [team_step_active] by retry
- 2026-12-18T23:51:41Z edit scripts/alongkit/yamlcfg.py
- 2026-12-18T23:51:42Z resolved denial d-123205 [team_step_active] by retry
- 2026-12-18T23:51:42Z edit scripts/alongkit/webdev/config.py
- 2026-12-18T23:51:43Z resolved denial d-34efa0 [team_step_active] by retry
- 2026-12-18T23:51:43Z edit tests/test_repoconfig.py
- 2026-12-18T23:51:44Z resolved denial d-e6861d [team_step_active] by retry
- 2026-12-18T23:51:44Z edit tests/test_repoconfig_migration.py
- 2026-12-18T23:51:45Z resolved denial d-154ee3 [team_step_active] by retry
- 2026-12-18T23:51:45Z edit tests/test_pipeline_orchestrator.py
- 2026-12-18T23:51:46Z resolved denial d-8f3d47 [team_step_active] by retry
- 2026-12-18T23:51:46Z edit tests/test_orchestration_profiles.py
- 2026-12-18T23:51:47Z resolved denial d-12a623 [team_step_active] by retry
- 2026-12-18T23:51:47Z edit tests/test_webdev_services.py
- 2026-12-18T23:52:40Z step 4: in-progress -> passed
- 2026-12-18T23:56:06Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - Shared `yamlcfg` engine, `repoconfig`, schema, example

VERDICT: PASS

##### Summary
- Added `config/along-repo-config.schema.json` and `config/along-repo-config.example.yaml` covering all 22 top-level keys (`additionalProperties: false`).
- Extracted shared YAML parsing, caching, `_require_yaml()` import flag, Compose secret checking (including `telemetry.openobserve.auth` and `*.headers.Authorization`), `.env` secret extraction, atomic round-trip editing, git-ignore helpers (`ensure_env_ignored`, `check_env_git_safety`), and transactional multi-source legacy migration (`migrate_legacy_files`) into `scripts/alongkit/yamlcfg.py`.
- Refactored `scripts/alongkit/hostconfig.py` onto `alongkit.yamlcfg` (+53/-332 lines), preserving every public/private symbol expected by existing hostconfig tests.
- Added `scripts/alongkit/repoconfig.py` with zero-import `os.stat` absent fast path, read-only unmigrated legacy fallback in memory, forbidden security key / `write_roots` / `profile: autonomous` stripping, literal secret refusal, `validate_repo_config`, `edit_repo_config`, `migrate_repo_config`, and `find_root_dotenv_only_vars`.
- Updated `scripts/alongkit/envcfg.py` `load_dotenv_vars` to stop reading root `<repo>/.env` and adopt `extra_dirs > .along/.env > <global_dir>/.env` precedence (with optional `global_dir` for hermetic isolation).
- Added 10 `unittest.TestCase` tests in `tests/test_repoconfig.py`.

##### Verification
- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_repoconfig.py tests/test_hostconfig.py tests/test_hostconfig_migration.py -q` -> `Ran 40 tests in 1.109s OK`.

### Review step-2

#### Review: Step 2 - Shared repo migration, CLI, doctor, migrate_protocol

VERDICT: PASS

##### Summary
- Extended `scripts/alongkit/commands/config.py` `along config migrate` with `--scope {host,repo,all}` (default `host`, preserving exact JSON output keys) and `--dry-run`.
- Added `_doctor_repo_config_checks` in `scripts/alongkit/commands/doctor.py`:
  - Plain `along doctor` never writes; `along doctor --fix` invokes `repoconfig.migrate_repo_config(repo_root)`.
  - Emits `[FAIL]` on `.along/.env` git-safety violations (tracked or unignored), security violations, and schema validation errors.
  - Emits `[WARN]` on unmigrated legacy repo config, stale legacy files alongside `.along/config.yaml`, unmapped `legacy:` keys, and `${VAR}` references defined only in root `<repo>/.env`.
- Hooked `step_migrate_repo_config` into `scripts/migrate_protocol.py` (both standalone heal pass and Step 18), referencing legacy filenames only via `yamlcfg.find_legacy_repo_files`.
- Added 12 `unittest.TestCase` tests in `tests/test_repoconfig_migration.py` covering fresh noop, released JSON, flat feedback keys, merge order, stale legacy, rerun noop, secret extraction to git-ignored `.along/.env`, refusal on `!.env`, forbidden key stripping, dry run, `--scope repo`, and default `--scope host` JSON compatibility.

##### Verification
- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_repoconfig_migration.py tests/test_config_cli.py tests/test_hostconfig_migration.py -q` -> `Ran 30 tests in 3.371s OK`.

### Review step-3

#### Review: Step 3 - Switch all 16 readers/writers, error messages, and `along init`

VERDICT: PASS

##### Summary
- Switched all 16 call sites (R1-R16) to `alongkit.repoconfig`:
  - `attribution.py`, `budget.py`, `entities/decisions.py`, `hooks/config.py`, `profiles.py`, `verify.py`, `repo.py`, `along_version_bump.py`, `commands/doctor.py`, `diagnostics.py`, `telegram.py`, `service_config.py`, `commands/config.py`, `orchestration_profiles.py`, `telemetry/otlp.py`, `webdev/config.py`.
- Replaced `commands/config.py` `_load_repo_yaml` / `_save_repo_yaml` with `repoconfig.edit_repo_config`; added stale legacy warning forwarding in `_handle_show`.
- Updated `service_config.load_service_env` to pass `global_dir=resolved_global or ""` to `envcfg.load_dotenv_vars` (preserving host-over-repo trust boundary for daemon secrets and hermeticity when `environ={}`) and updated docstring to drop root `<repo>/.env`.
- Updated `along_init.py` `scaffold_state_dir` to seed `.along/config.yaml` from `along-repo-config.example.yaml` on non-nested repos without legacy config files, and call `yamlcfg.ensure_env_ignored(root)`.
- Updated error/help strings naming `.along/config.json` in `gates.py`, `lifecycle.py`, `along_hook.py`, `doctor.py`, `verify.py`, `attribution.py`, `budget.py`, `hooks/config.py`, `profiles.py`, `service_config.py`, `entities/decisions.py`.
- Updated existing tests seeding `.along/config.json` to `.along/config.yaml` (plus fixed `test_config_cli.py`, `test_telegram.py`, and `test_telemetry_otlp.py` expectations for the single-file and security-boundary rules).
- Added 4 doctor & `along_init` tests to `tests/test_repoconfig_migration.py`.
- Verified `git grep -n -e '"config.json"' -e '"config.yml"' -e '"along.json"' -e '"along.yaml"' -- scripts/` shows zero legacy repo config readers outside `yamlcfg.py` (remaining hits are Cursor `cli-config.json`, `mcp_config.json`, `tsconfig.json`, and host `config.json`).

##### Verification
- Parallel Step 3 run (`test_repoconfig_migration.py` + 19 affected test modules): 342 passed, 234 subtests passed; 3 failures in `test_ai_coauthor_attribution.py` due to missing `textio` import.
- Fixed import in `tests/test_ai_coauthor_attribution.py` and re-ran: `Ran 26 tests in 0.489s OK`.

### Review step-4

#### Review: Step 4 - ADR, docs/skills, KB sync, AC4 verification, lint & sanitize

VERDICT: PASS

##### Summary
- Recorded `ADR-2026-12-19--unified-repo-config-yaml` via `python scripts/along_exec.py decision create ...` (published to `docs/decisions/`, recompiled `.along/DECISIONS.md` and `.along/CONSTRAINTS.md`).
- Updated all affected `docs/topic--*.md` articles (`cli-reference`, `setup-and-workflow`, `runtime-hooks-and-gates`, `multi-runtime-orchestration`, `vps-service-and-access`, `declarative-gates-and-traceability`, `webdev-verification`, `migrations`, `skills-reference`), `skills/*/SKILL.md` (`along-init`, `along-feedback`, `along-test`, `along-version-bump`), `skills/along-init/protocol-reference.md`, and `CHANGELOG.md`.
- Accepted reviewed KB drift for `docs/topic--migrations.md` and `docs/topic--skills-reference.md`, then ran `along_kb_sync.py` and `along_kb_sync.py --check` cleanly with zero drift and all 814 + 39 links verified.
- Verified AC4 on a throwaway git repo carrying a released multi-section `.along/config.json`:
  - `along config migrate --scope repo` exited 0; `git status --short` showed `D .along/config.json` and `?? .along/config.yaml`; `.along/` contained only `['config.yaml']` (no backup dir).
  - Rerun exited 0 with `-> No legacy repo config found; nothing to migrate.`.
- Verified `along lint` passed on all 42 changed files + 2 updated KB articles (0 violations; note pre-existing untouched `tests/test_declarative_gates.py:120` flagged by broad repo scan).
- Verified `along sanitize` scanned 1670 files with 0 banned characters.
- Addressed all 5 findings from the first Wrap Quality Gate run:
  1. Narrowed exception handlers in `scripts/alongkit/yamlcfg.py` and `scripts/alongkit/webdev/config.py` (passing `TestExceptionHandlingGate`).
  2. Renamed duplicate `_init_git_repo` helper to static method `_init_repo` in `tests/test_repoconfig.py` and `tests/test_repoconfig_migration.py` (passing `TestNoDuplicateHelpers`).
  3. Regenerated `.along/PROTOCOL.md` via `along update --local-only --no-hooks` (3 lines updated; `test_03b2_protocol_reference_matches_its_source` passes).
  4. Loaded `scripts/along_init.py` explicitly via `importlib.util.spec_from_file_location` in `test_along_init_scaffolds_config_yaml_and_ignores_env` with diagnostic output.
  5. Updated 7 tests (`test_pipeline_orchestrator.py`, `test_orchestration_profiles.py`, `test_webdev_services.py`) to seed `.along/.env` instead of root `<repo>/.env`.
- Re-ran targeted verification suite: `200 passed, 1 skipped in 21.11s`.

##### Verification
- `verify_ac4.py`: exit 0 (`D .along/config.json`, `?? .along/config.yaml`, `['config.yaml']`, rerun no-op).
- `python scripts/along_kb_sync.py` & `--check`: exit 0 (zero drift).
- `python scripts/along_exec.py lint <changed files>`: all checks passed.
- `python scripts/along_exec.py sanitize`: 1670 files scanned, no banned characters.
