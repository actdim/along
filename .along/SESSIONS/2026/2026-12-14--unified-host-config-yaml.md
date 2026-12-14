---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-14
slug: unified-host-config-yaml
agent: antigravity
branch: main
commit: 4c15f13e
summary: Consolidated ~/.along/config.json and service.yaml into ~/.along/config.yaml with hostconfig loader, lazy/CLI migration, secret guard, doctor checks, docs, and ADR
issues_advanced: []
issues_completed: [debt--unified-host-config-yaml]
decisions: [ADR-2026-12-14--unified-host-config-yaml]
files: [.along/DECISIONS/ADR-2026-12-14--unified-host-config-yaml.md, .along/GLOSSARY.md, .along/ISSUES/debt--unified-host-config-yaml.md, CHANGELOG.md, config/along-host-config.example.yaml, config/along-host-config.schema.json, docs/topic--autonomous-environment.md, docs/topic--cli-reference.md, docs/topic--multi-runtime-orchestration.md, docs/topic--runtime-hooks-and-gates.md, docs/topic--setup-and-workflow.md, docs/topic--vps-service-and-access.md, install.ps1, install.sh, packages/dashboard-ui/src/components/LoginDialog.tsx, scripts/along_feedback.py, scripts/alongkit/commands/config.py, scripts/alongkit/commands/daemon.py, scripts/alongkit/commands/doctor.py, scripts/alongkit/diagnostics.py, scripts/alongkit/hostconfig.py, scripts/alongkit/install.py, scripts/alongkit/repo.py, scripts/alongkit/service_config.py, scripts/alongkit/telegram.py, skills/along-feedback/SKILL.md, tests/test_config_cli.py, tests/test_dashboard_runs_api.py, tests/test_feedback.py, tests/test_hook_activation.py, tests/test_hostconfig.py, tests/test_hostconfig_migration.py, tests/test_installers.py, tests/test_service_auth.py, tests/test_skills_and_scripts.py, tests/test_telegram.py]
---

# Session: Unified host config yaml

## Summary
Consolidated ~/.along/config.json and service.yaml into ~/.along/config.yaml with hostconfig loader, lazy/CLI migration, secret guard, doctor checks, docs, and ADR

## Decisions
- [ADR-2026-12-14--unified-host-config-yaml]

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Research

#### Research & Findings: unified-host-config-yaml

##### Target Symbols and Files
- Infrastructure: `scripts/alongkit/textio.py` (`write_text` atomic replace), `bootstrap.py` (`require`), `exceptions.py` (`AlongError`, `CommandError`, `ValidationError`), `envcfg.py` (`ENV_VAR_RE`, `has_env_ref`, `interpolate_data`, `parse_env_file`, `load_dotenv_vars`).
- Readers & writers (Plan R1-R9):
  - R1: `scripts/alongkit/diagnostics.py` (`GLOBAL_ALONG_DIR`, `GLOBAL_CONFIG_FILE`, `DEFAULT_CONFIG`, `ConfigManager.load_config`, `ConfigManager.init_global_config`)
  - R2: `scripts/along_feedback.py` (`GLOBAL_CONFIG_FILE`, `TelegramTransport`, `WebhookTransport`, `config [init|show|path]`)
  - R3: `scripts/alongkit/telegram.py` (`resolve_settings`)
  - R4: `scripts/alongkit/repo.py` (`global_along_dir`, `configured_context_roots`, `declared_root`)
  - R5/R6: `scripts/alongkit/service_config.py` (`resolve_global_dir`, `load_service_env`, `_discover_host_config_files`, `_collect_config_layers`, `_apply_host_section`, `resolve_operational_defaults`, `load_service_config`)
  - R7: `scripts/alongkit/commands/config.py` (`_load_host_json`, `_save_host_json`, `_handle_set`, `_handle_unset`, `_handle_show`, `_print_help`)
  - R8: `install.ps1`, `install.sh`, `scripts/alongkit/install.py` (`planned_files`), `config/`
  - R9: `scripts/alongkit/commands/daemon.py` (`validate_service_bind_config`), `packages/dashboard-ui/src/components/LoginDialog.tsx`
  - Doctor: `scripts/alongkit/commands/doctor.py` (`_doctor_runtime_checks`, `handle_doctor_command`)
- Tests: `tests/test_service_auth.py`, `tests/test_config_cli.py`, `tests/test_dashboard_runs_api.py`, `tests/test_feedback.py`, `tests/test_telegram.py`, `tests/test_hook_activation.py`, `tests/test_installers.py`, `tests/test_skills_and_scripts.py`, `tests/test_diagnostics_profiles.py`, `tests/test_diagnostics_untracked.py`, `tests/test_issue_drafts.py`, `tests/test_alongkit.py`.
- Docs / ADR / Changelog: `docs/topic--setup-and-workflow.md`, `docs/topic--autonomous-environment.md`, `docs/topic--vps-service-and-access.md`, `docs/topic--cli-reference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--runtime-hooks-and-gates.md`, `skills/along-feedback/SKILL.md`, `.along/GLOSSARY.md`, `CHANGELOG.md`, `.along/DECISIONS/ADR-2026-12-14--explicit-runtime-config-and-precedence.md`.

##### Constraints & Risks
- `tests/test_alongkit.py` enforces: no duplicate top-level helper names across `scripts/`, `dashboard/`, `tests/` vs `scripts/alongkit/`; no bare `except:` or swallowed `except Exception:`; no raw `os.path.relpath` in `scripts/alongkit/`; all `commands/*.py` refuse `__main__` and avoid `sys.exit`.
- Avoid import cycle `repo` <-> `hostconfig` <-> `service_config`: lazy imports inside functions.
- `edit_host_config` needs a fallback built-in example template when running from `~/.along/bin` or wheel (where repo-root `config/` is absent), kept identical to `config/along-host-config.example.yaml`.
- Unisolated tests (`tests/test_diagnostics_profiles.py`, `tests/test_diagnostics_untracked.py`, `tests/test_issue_drafts.py`, `tests/test_feedback.py` `test_06_cli_execution_flow`) read real `~`: lazy migration during tests must NOT unexpectedly mutate developer `~/.along/` unless `ALONG_HOME`/temp home is used, or `load_host_config` / `doctor` behavior must be verified carefully against those tests!

##### Architectural Patterns
- Atomic file writes via `textio.write_text(..., atomic=True, newline="\n")`.
- Round-trip YAML via `ruamel.yaml` (`YAML(typ="rt")`) to preserve comments and key ordering.
- Clean ASCII only, no `file://` links, no stubs.

### Execution Trace

#### Execution Trace: unified-host-config-yaml
- 2026-12-14T21:55:19Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-14T21:55:48Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-12-14T22:01:14Z step 1: pending -> in-progress
- 2026-12-14T22:02:38Z edit config/along-host-config.example.yaml
- 2026-12-14T22:02:39Z edit config/along-host-config.schema.json
- 2026-12-14T22:02:40Z edit scripts/alongkit/hostconfig.py
- 2026-12-14T22:02:41Z edit tests/test_hostconfig.py
- 2026-12-14T22:03:24Z step 1: in-progress -> passed
- 2026-12-14T22:03:25Z step 2: pending -> in-progress
- 2026-12-14T22:04:13Z edit scripts/alongkit/hostconfig.py (x4)
- 2026-12-14T22:04:14Z edit scripts/alongkit/commands/config.py
- 2026-12-14T22:04:31Z edit tests/test_hostconfig_migration.py
- 2026-12-14T22:04:54Z step 2: in-progress -> passed
- 2026-12-14T22:04:54Z step 3: pending -> in-progress
- 2026-12-14T22:06:43Z edit scripts/alongkit/repo.py
- 2026-12-14T22:06:44Z edit scripts/alongkit/telegram.py
- 2026-12-14T22:06:45Z edit scripts/alongkit/diagnostics.py
- 2026-12-14T22:06:46Z edit scripts/along_feedback.py
- 2026-12-14T22:07:30Z edit scripts/alongkit/service_config.py
- 2026-12-14T22:07:31Z edit scripts/alongkit/commands/config.py
- 2026-12-14T22:07:32Z edit scripts/alongkit/commands/daemon.py
- 2026-12-14T22:07:33Z edit packages/dashboard-ui/src/components/LoginDialog.tsx
- 2026-12-14T22:07:34Z edit scripts/alongkit/install.py
- 2026-12-14T22:07:35Z edit install.ps1
- 2026-12-14T22:07:36Z edit install.sh
- 2026-12-14T22:08:26Z edit tests/test_hostconfig_migration.py
- 2026-12-14T22:08:27Z edit tests/test_service_auth.py
- 2026-12-14T22:08:28Z edit tests/test_config_cli.py
- 2026-12-14T22:08:29Z edit tests/test_dashboard_runs_api.py
- 2026-12-14T22:08:30Z edit tests/test_feedback.py
- 2026-12-14T22:08:31Z edit tests/test_telegram.py
- 2026-12-14T22:08:32Z edit tests/test_hook_activation.py
- 2026-12-14T22:08:33Z edit tests/test_installers.py
- 2026-12-14T22:08:34Z edit tests/test_skills_and_scripts.py
- 2026-12-14T22:08:46Z edit tests/test_config_cli.py
- 2026-12-14T22:12:47Z step 3: in-progress -> passed
- 2026-12-14T22:12:48Z step 4: pending -> in-progress
- 2026-12-14T22:13:46Z edit scripts/alongkit/commands/doctor.py
- 2026-12-14T22:13:47Z edit tests/test_config_cli.py
- 2026-12-14T22:13:48Z edit docs/topic--setup-and-workflow.md
- 2026-12-14T22:13:49Z edit docs/topic--autonomous-environment.md
- 2026-12-14T22:13:50Z edit docs/topic--vps-service-and-access.md
- 2026-12-14T22:13:51Z edit docs/topic--cli-reference.md
- 2026-12-14T22:13:52Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-14T22:13:53Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-14T22:13:54Z edit skills/along-feedback/SKILL.md
- 2026-12-14T22:13:55Z edit .along/GLOSSARY.md
- 2026-12-14T22:13:56Z edit CHANGELOG.md
- 2026-12-14T22:14:13Z edit docs/topic--vps-service-and-access.md
- 2026-12-14T22:15:18Z edit .along/DECISIONS/ADR-2026-12-14--unified-host-config-yaml.md (x2)
- 2026-12-14T22:16:35Z step 4: in-progress -> passed
- 2026-12-14T22:20:53Z edit .along/ISSUES/debt--unified-host-config-yaml.md

### Review step-1

#### Review: Step 1 - hostconfig module and schema

##### Checks
- `python -m compileall -q scripts/alongkit/hostconfig.py tests/test_hostconfig.py`: passed
- `python .along/scripts/test.py -q tests/test_hostconfig.py tests/test_alongkit.py`: 107 tests passed, Quality Gate canonical paths & exception handling clean
- `along graph-impact scripts/alongkit/hostconfig.py`: 0 unexpected impacted nodes
- Requirements checked: REQ-1 (single host config module & schema), REQ-2 (literal secret refusal & `*_env` validation), REQ-5 (JSON schema & validator parity), REQ-6 (comment-preserving atomic `edit_host_config`).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py -q tests/test_hostconfig.py tests/test_alongkit.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-5, REQ-6]
- Blast Radius: EXECUTED (PASS) [code_review_graph]
- Documentation Parity: SKIPPED (no public CLI/docs changes in Step 1)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - Migration from ~/.along/config.json

##### Checks
- `python -m compileall -q scripts/alongkit/hostconfig.py scripts/alongkit/commands/config.py tests/test_hostconfig_migration.py`: passed
- `python .along/scripts/test.py -q tests/test_hostconfig.py tests/test_hostconfig_migration.py tests/test_config_cli.py tests/test_alongkit.py`: 120 tests passed, Quality Gate clean
- Requirements checked: REQ-2 (secret extraction to `~/.along/.env` without printing secret values), REQ-3 (idempotent migration, byte-identical backup under `.migration-backup/<UTC>/config.json`, `stale-json` warning when both exist, lazy load + `along config migrate` CLI).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py -q tests/test_hostconfig.py tests/test_hostconfig_migration.py tests/test_config_cli.py tests/test_alongkit.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2, REQ-3]
- Blast Radius: EXECUTED (PASS) [static + code_review_graph]
- Documentation Parity: SKIPPED (CLI docs updated in Step 4 per plan)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - Switch every reader, drop service.yaml

##### Checks
- `python -m compileall -q scripts/alongkit scripts/along_feedback.py tests`: passed
- `python .along/scripts/test.py -q tests/test_hostconfig.py tests/test_hostconfig_migration.py tests/test_service_auth.py tests/test_config_cli.py tests/test_dashboard_runs_api.py tests/test_feedback.py tests/test_telegram.py tests/test_hook_activation.py tests/test_installers.py tests/test_skills_and_scripts.py tests/test_alongkit.py tests/test_orchestrator.py tests/test_domain_exceptions.py tests/test_cli_argparse.py`: 339 tests passed (4 skipped), Quality Gate clean
- `Select-String` across `scripts/`: zero `service.yaml|yml|json` references and zero host `config.json` paths outside `hostconfig.py` migration code.
- Requirements checked: REQ-1, REQ-2, REQ-4, REQ-5, REQ-6 across R1-R9 (`diagnostics`, `along_feedback`, `telegram`, `repo`, `service_config`, `commands/config`, `commands/daemon`, `LoginDialog.tsx`, `install.py`, `install.ps1`, `install.sh`).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [339 passed, 4 skipped]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-4, REQ-5, REQ-6]
- Blast Radius: EXECUTED (PASS) [static grep + test_alongkit]
- Documentation Parity: SKIPPED (handled in Step 4 per plan)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - Doctor, docs, decision record

##### Checks
- `along decision sync`, `along kb-sync`, `along issue sync`: clean
- `along doctor --entities`: 0 errors, 0 warnings across 914 entities
- `along sanitize`: 1568 files scanned, no banned characters
- `along lint --worktree`: all checks passed
- `python .along/scripts/test.py -q tests/test_config_cli.py tests/test_context_budget.py tests/test_sanitizer.py tests/test_kb_sync.py tests/test_kb_search.py tests/test_skills_and_scripts.py tests/test_alongkit.py`: 252 tests passed
- Requirements checked: REQ-1 through REQ-6, `along doctor` host config validation (`[OK]`, `[FAIL]` literal secrets & schema errors, `[WARN]` stale `config.json` / leftover `service.yaml` / unknown & legacy keys), docs parity, CHANGELOG Unreleased breaking entry, ADR `ADR-2026-12-14--unified-host-config-yaml`.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [252 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3, REQ-4, REQ-5, REQ-6]
- Blast Radius: EXECUTED (PASS) [kb-sync, doctor --entities, lint --worktree]
- Documentation Parity: EXECUTED (PASS) [docs/, skills/along-feedback/SKILL.md, CHANGELOG.md, ADR]
- Clean Typography: EXECUTED (PASS) [along sanitize]
