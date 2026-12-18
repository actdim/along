---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: compose-style-env-references
agent: antigravity
branch: main
commit: ef4834d0
summary: Replace legacy env syntax and api_key_env with Docker Compose interpolation and plain api_key
issues_advanced: []
issues_completed: [debt--compose-style-env-references]
decisions: []
files: [.along/ISSUES/debt--compose-style-env-references.md, .along/ISSUES/debt--compose-style-env-references/plan.md, .env.example, config/along-host-config.example.yaml, config/along-host-config.schema.json, docs/topic--cli-reference.md, docs/topic--local-inference.md, docs/topic--multi-runtime-orchestration.md, docs/topic--vps-service-and-access.md, docs/topic--webdev-verification.md, scripts/along_feedback.py, scripts/alongkit/commands/doctor.py, scripts/alongkit/commands/inference.py, scripts/alongkit/envcfg.py, scripts/alongkit/hostconfig.py, scripts/alongkit/inference.py, scripts/alongkit/orchestration_profiles.py, scripts/alongkit/orchestrator.py, scripts/alongkit/service_config.py, scripts/alongkit/webdev/config.py, scripts/alongkit/webdev/schema.py, skills/along-feedback/SKILL.md, skills/along-webdev/SKILL.md, tests/conformance/acp_probe.py, tests/pipelines/opencode-two-stage/pipeline.yaml, tests/test_dashboard_runs_api.py, tests/test_envcfg.py, tests/test_hostconfig.py, tests/test_hostconfig_migration.py, tests/test_inference.py, tests/test_inference_cli.py, tests/test_inference_integration.py, tests/test_orchestration_profiles.py, tests/test_pipeline_orchestrator.py, tests/test_service_auth.py, tests/test_telegram.py, tests/test_webdev_scenarios.py, tests/test_webdev_services.py, tests/webdev/dashboard-interactive-hud/scenario.yaml, tests/webdev/dashboard-visual-smoke/pipeline.yaml, tests/webdev/dashboard-visual-smoke/scenario.yaml]
---

# Session: Compose style env references

## Summary
Replace legacy env syntax and api_key_env with Docker Compose interpolation and plain api_key

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: compose-style-env-references
- 2026-12-18T23:07:20Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-18T23:07:58Z step 1: pending -> in-progress
- 2026-12-18T23:08:33Z edit scripts/alongkit/envcfg.py
- 2026-12-18T23:08:34Z edit scripts/alongkit/webdev/config.py
- 2026-12-18T23:08:35Z edit scripts/alongkit/webdev/schema.py
- 2026-12-18T23:08:36Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-18T23:08:37Z edit scripts/alongkit/service_config.py
- 2026-12-18T23:08:59Z edit scripts/alongkit/envcfg.py
- 2026-12-18T23:09:00Z edit scripts/alongkit/webdev/schema.py
- 2026-12-18T23:09:01Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-18T23:09:12Z edit tests/test_envcfg.py
- 2026-12-18T23:09:21Z edit tests/test_webdev_scenarios.py
- 2026-12-18T23:09:22Z edit tests/test_webdev_services.py
- 2026-12-18T23:09:34Z edit scripts/alongkit/orchestrator.py
- 2026-12-18T23:09:35Z edit tests/test_orchestration_profiles.py
- 2026-12-18T23:10:10Z edit tests/test_envcfg.py
- 2026-12-18T23:10:36Z edit tests/test_orchestration_profiles.py (x2)
- 2026-12-18T23:10:49Z step 1: in-progress -> passed
- 2026-12-18T23:10:54Z step 2: pending -> in-progress
- 2026-12-18T23:11:59Z edit scripts/alongkit/hostconfig.py
- 2026-12-18T23:12:00Z edit scripts/alongkit/inference.py
- 2026-12-18T23:12:01Z edit scripts/alongkit/commands/inference.py
- 2026-12-18T23:12:02Z edit config/along-host-config.schema.json
- 2026-12-18T23:12:03Z edit config/along-host-config.example.yaml
- 2026-12-18T23:12:22Z edit tests/test_hostconfig.py
- 2026-12-18T23:12:23Z edit tests/test_hostconfig_migration.py
- 2026-12-18T23:12:24Z edit tests/test_inference.py
- 2026-12-18T23:12:25Z edit tests/test_inference_cli.py
- 2026-12-18T23:12:26Z edit tests/test_inference_integration.py
- 2026-12-18T23:12:31Z edit tests/conformance/acp_probe.py
- 2026-12-18T23:13:06Z step 2: in-progress -> passed
- 2026-12-18T23:13:11Z step 3: pending -> in-progress
- 2026-12-18T23:13:36Z edit scripts/alongkit/commands/doctor.py
- 2026-12-18T23:13:37Z edit scripts/along_feedback.py
- 2026-12-18T23:13:38Z edit .env.example
- 2026-12-18T23:13:39Z edit skills/along-feedback/SKILL.md
- 2026-12-18T23:13:40Z edit skills/along-webdev/SKILL.md
- 2026-12-18T23:13:51Z edit docs/topic--cli-reference.md
- 2026-12-18T23:13:52Z edit docs/topic--local-inference.md
- 2026-12-18T23:13:53Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-18T23:13:54Z edit docs/topic--vps-service-and-access.md
- 2026-12-18T23:13:56Z edit docs/topic--webdev-verification.md
- 2026-12-18T23:14:09Z edit tests/pipelines/opencode-two-stage/pipeline.yaml
- 2026-12-18T23:14:10Z edit tests/webdev/dashboard-interactive-hud/scenario.yaml
- 2026-12-18T23:14:12Z edit tests/webdev/dashboard-visual-smoke/pipeline.yaml
- 2026-12-18T23:14:13Z edit tests/webdev/dashboard-visual-smoke/scenario.yaml
- 2026-12-18T23:14:14Z edit tests/test_dashboard_runs_api.py
- 2026-12-18T23:14:15Z edit tests/test_pipeline_orchestrator.py
- 2026-12-18T23:14:18Z edit tests/test_service_auth.py
- 2026-12-18T23:14:20Z edit tests/test_telegram.py
- 2026-12-18T23:14:22Z edit tests/test_hostconfig_migration.py
- 2026-12-18T23:15:28Z edit .along/ISSUES/debt--compose-style-env-references.md
- 2026-12-18T23:15:31Z edit .along/ISSUES/debt--compose-style-env-references/plan.md
- 2026-12-18T23:15:39Z step 3: in-progress -> passed
- 2026-12-18T23:23:09Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: Docker Compose interpolation in alongkit.envcfg and preserve_paths

- Scope: `scripts/alongkit/envcfg.py`, `scripts/alongkit/webdev/config.py`, `scripts/alongkit/webdev/schema.py`, `scripts/alongkit/orchestration_profiles.py`, `scripts/alongkit/service_config.py`, `scripts/alongkit/orchestrator.py`, `tests/test_envcfg.py`, `tests/test_orchestration_profiles.py`, `tests/test_webdev_scenarios.py`, `tests/test_webdev_services.py`.
- Requirements verified: REQ-1, REQ-2, REQ-4 (helper portion), REQ-5.
- Checks:
  - Single-pass character scanner supports `$$`, `${VAR}`, `${VAR:-default}`, `${VAR-default}`, `${VAR:?err}`, `${VAR?err}`, nested defaults/messages, and rejects `${env:...}` with `EnvInterpolationError`.
  - `EnvInterpolationError` subclasses `(AlongError, ValueError)` and emits dotted key paths with list indices without leaking any env values.
  - `has_env_ref`, `extract_single_env_var`, `mask_env_refs`, `find_legacy_env_refs`, and `rewrite_legacy_env_string` implemented and escape-aware (`$$`-safe). `ENV_VAR_RE` and `webdev/config.py:ENV_REF_RE` removed.
  - Explicit `preserve_paths` and `source=` passed at `webdev/config.py`, `webdev/schema.py` (`SCENARIO_PRESERVE_PATHS`), `orchestration_profiles.py` (`PIPELINE_PRESERVE_PATHS`), and `service_config.py`.
  - `tests/test_envcfg.py` uses `unittest.TestCase` (15 tests, matching repo `test.py` runner).
  - Step 1 tests passed: `tests/test_envcfg.py` (15), `tests/test_webdev_services.py` (8), `tests/test_orchestration_profiles.py` (13). `tests/test_webdev_scenarios.py` awaits Step 3 update of `tests/webdev/dashboard-visual-smoke/pipeline.yaml`.
  - `load_dotenv_vars` / `load_env_vars` precedence and root `.env` behavior untouched.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [ALONG_TEST_MODE=affected python .along/scripts/test.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-4, REQ-5]
- Blast Radius: DEGRADED (PASS) [static search via git grep]
- Documentation Parity: SKIPPED (pending Step 3 doc sweep)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 Review: Remove api_key_env and check_env_var_names, wire plain api_key and host migration

- Scope: `scripts/alongkit/hostconfig.py`, `scripts/alongkit/inference.py`, `scripts/alongkit/commands/inference.py`, `config/along-host-config.schema.json`, `config/along-host-config.example.yaml`, `tests/conformance/acp_probe.py`, `tests/test_hostconfig.py`, `tests/test_hostconfig_migration.py`, `tests/test_inference.py`, `tests/test_inference_cli.py`, `tests/test_inference_integration.py`.
- Requirements verified: REQ-3, REQ-4.
- Checks:
  - Removed `check_env_var_names`, `_format_env_name_error`, `ENV_VAR_NAME_RE`, and the `_env` exemption in `_is_secret_key` (now checks both key and base name without trailing `_env`, catching `foo_api_key_env` while keeping `auto_redact_secrets` allowed).
  - Replaced `api_key_env` with plain `api_key` in `hostconfig`, schema, example template, `inference.py`, `commands/inference.py`, and `acp_probe.py`.
  - Preserved uninterpolated `HostConfig.inference_raw` at all four construction sites; `Endpoint.api_key_ref` resolves via `envcfg.resolve_env_string` and derives single var via `extract_single_env_var` or `ALONG_INFERENCE_KEY_<NAME>` (D3).
  - OpenCode `{env:NAME}` inside `OPENCODE_CONFIG_CONTENT` left untouched.
  - Existing host migration (`migrate_legacy_json`) rewrites `${env:...}` -> `${...}` and `inference.endpoints.<name>.api_key_env: NAME` -> `api_key: "${NAME}"` in-place with `.migration-backup/` backup, comment preservation, and idempotence.
  - `validate_host_config` emits the targeted migration error message for legacy `api_key_env`.
  - Step 2 tests passed: 52 ran, 0 failed (1 live inference test skipped).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [ALONG_TEST_MODE=affected python .along/scripts/test.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [static search via git grep]
- Documentation Parity: SKIPPED (pending Step 3 doc sweep)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 Review: Doctor detector, docs, skills, and fixtures sweep

- Scope: `scripts/alongkit/commands/doctor.py`, `scripts/along_feedback.py`, `.env.example`, `skills/along-feedback/SKILL.md`, `skills/along-webdev/SKILL.md`, `docs/topic--cli-reference.md`, `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--vps-service-and-access.md`, `docs/topic--webdev-verification.md`, `llms-full.txt`, `tests/pipelines/opencode-two-stage/pipeline.yaml`, `tests/webdev/**`, `tests/test_dashboard_runs_api.py`, `tests/test_hostconfig_migration.py`, `tests/test_pipeline_orchestrator.py`, `tests/test_service_auth.py`, `tests/test_telegram.py`.
- Requirements verified: REQ-6.
- Checks:
  - `_doctor_host_config_checks` runs `hostconfig.migrate_legacy_json(global_dir=gdir)` and prints one `[INFO]` line per rewritten key (D6), with deduplicated warnings and zero duplicate rewrite logic.
  - `_doctor_legacy_env_refs_checks` flags leftover `${env:...}` via `envcfg.find_legacy_env_refs` and leftover `api_key_env` keys in tracked repo config/orchestration/webdev files with `[FAIL]` and the rewritten Compose form.
  - `git grep -n -e '${env:' -e 'api_key_env' -- scripts config skills docs tests .env.example` shows only historical ADR `docs/decisions/ADR-2026-12-14--unified-host-config-yaml.md`, prose noting rejection/migration in `topic--cli-reference.md` and `topic--multi-runtime-orchestration.md`, detectors/migration in `envcfg.py`, `hostconfig.py`, `doctor.py`, and their tests.
  - `python scripts/along_kb_sync.py` and `--check` exited 0 (811 relative links verified; `llms-full.txt` regenerated).
  - `python scripts/along_exec.py sanitize` exited 0 (1663 files scanned, no banned characters).
  - Note: `along lint` on the whole `tests/` dir hits pre-existing `tests/test_declarative_gates.py:120` (deliberate anti-stub gate test fixture, untouched by this issue).
  - Step 3 tests passed: 57 ran, 0 failed (`test_hostconfig_migration.py`, `test_orchestration_profiles.py`, `test_webdev_scenarios.py`, `test_webdev_services.py`, `test_config_cli.py`). Final full suite executes in `along wrap`.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [ALONG_TEST_MODE=affected python .along/scripts/test.py; full suite deferred to wrap]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-6]
- Blast Radius: DEGRADED (PASS) [static search via git grep]
- Documentation Parity: EXECUTED (PASS) [along_kb_sync.py --check exit 0]
- Clean Typography: EXECUTED (PASS) [along sanitize exit 0]
