# Plan: Explicit Runtime Configuration, Operational Precedence & `along config` CLI

Execution Mode: Role-Based

## Scope & Architecture
Remove silent `"claude-code"` / `"opencode"` runtime fallbacks across `alongkit`, unify operational runtime/model/effort resolution in one helper with provenance, fix the existing double application of `~/.along/config.json`, add fail-fast preflight before real LLM calls, implement `along config show|set|unset`, and update `along doctor`, skills, docs and tests.

This is a **breaking behavior change** in two places, recorded in an ADR before any source edit:
1. Unconfigured hosts no longer run `claude-code` implicitly; LLM runs fail fast with an `along config set` hint.
2. Operational precedence changes: repo `.along/config.*` now overrides host top-level operational defaults (today host `service.yaml` overrides repo, see `load_service_config` step 3 and the module docstring).

### Target precedence (operational keys only: `runtime`, `model`, `effort`, `concurrency`, `worktree`, `poll_interval`, `max_command_age`, `conflict_window`)

| Rank (low -> high) | Source | Notes |
| :--- | :--- | :--- |
| 1 | `~/.along/config.json` | Host-wide defaults; applied ONCE (fixes current double application at `service_config.py` steps 1 and 3). |
| 2 | `~/.along/service.yaml` top-level / `--config` / `ALONG_SERVICE_CONFIG` | Host-wide defaults. |
| 3 | Repo `along.json`, `along.yaml`, `.along/config.json`, `.along/config.yaml`, `.along/config.yml` | In that order; later file wins (unchanged). |
| 4 | Host `service.yaml` `repos.<repo_key>` | Most specific operator intent for this repo on this host; stays above repo so a VPS operator can pin a runtime without env. |
| 5 | Env: `ALONG_PIPELINE_RUNTIME`, `ALONG_PIPELINE_MODEL`, `ALONG_PIPELINE_EFFORT` | From the merged env map (process env > host `.env` > repo `.env`). `ALONG_RUNTIME` is NOT used: it already means "which harness hosts this process" (`runtime.is_cowork_env`). |
| 6 | Explicit CLI / UI / API run overrides | Unchanged. |

Security keys (`REPO_FORBIDDEN_SECURITY_KEYS`) stay host-only and are still ignored with a warning in repo files. The `autonomous` profile stays env-only (`profiles.autonomous_from_env`); `along config` never writes `profile`.

### Role resolution
Per-role settings live under `roles.<role>.{runtime,model,effort}` in the same config files. Effective role value = role-specific value from the highest-ranked source that sets it, else the resolved top-level operational value, else `None`. Named profiles (`orchestration_profiles`) keep their explicit per-role runtimes when a user explicitly selects them (for example `cross-tiered` keeps `opencode` for implementer: choosing that profile is an explicit choice, not a silent fallback). Only `direct` and `team-native`, which are used implicitly, lose hardcoded runtimes and inherit the resolved default.

### Out of scope
- `environment.DEFAULT_RUNTIMES` (list of CLIs installed into the Docker image, not a runtime selection).
- Hook adapters and `along_hook.py` runtime names.
- `tests/pipelines/opencode-two-stage/pipeline.yaml` (an explicit runtime-specific fixture).
- Moving secrets or changing `.env` precedence.

## Sequential Steps

### Step 0: ADR
- **Owner**: Architect.
- **Changes**: Record the ADR via `/along-decision-sync`: "Explicit runtime configuration and operational precedence" (context, the table above, the `repos.<key>` decision, env var naming, migration guidance). Referenced from `along wrap --decisions`.
- **Verification**: `along lint` on the ADR file.

### Step 1: Core resolution, precedence fix & preflight helpers
- **Owner**: Core Engine (`scripts/alongkit/service_config.py`, `scripts/alongkit/orchestration_profiles.py`, `scripts/alongkit/runner/__init__.py` read-only for binary names).
- **Changes**:
  - `DEFAULT_RUNTIME: Optional[str] = None`; `ServiceConfig.runtime: Optional[str] = None`; update consumers that assume `str` (`daemon.py` status payload, `dashboard/api/runs_api.py`).
  - Reorder `load_service_config` to the table above: apply `~/.along/config.json` once, other host files top-level before repo, `repos.<key>` blocks after repo; security sub-blocks keep their current host-only handling.
  - Add env layer for `ALONG_PIPELINE_RUNTIME` / `ALONG_PIPELINE_MODEL` / `ALONG_PIPELINE_EFFORT`.
  - Add `resolve_operational_defaults(repo_root, *, role=None, environ=None, global_dir=None, cli_overrides=None)` in `service_config.py` returning a frozen dataclass: `runtime`, `model`, `effort`, `binary` (resolved path or `None`) and per-field provenance (`host-config`, `host-service`, `repo:<relpath>`, `host-repo`, `env`, `cli`, `unset`). It is the only resolver; `orchestration_profiles`, `orchestrator`, `commands.ops`, `commands.config`, `commands.doctor` call it (no duplicate helpers).
  - Add `RuntimeNotConfiguredError(ValueError)` and `preflight_runtime(resolved, *, binary_override=None)`: raises when `runtime` is `None` or its binary is not found. Binary name comes from the runner class (`RUNNER_MAP[runtime].default_binary` via `BaseRunner.resolve_binary`), honoring an explicit `--binary` / `binary_path`. The message names the missing piece and the exact fix: `along config set --runtime <name> [--scope repo|host]`.
  - `orchestration_profiles.py`: replace `${env:ALONG_PIPELINE_RUNTIME:-claude-code}` with `${env:ALONG_PIPELINE_RUNTIME:-}` in `BUILTIN_PIPELINES`; drop hardcoded runtimes from `direct` / `team-native`; remove `"claude-code"` fallbacks in `validate_profile_dict` (lines ~261, ~273), `_normalize_stage_dict` (~364) and stage merge (~483), leaving `None` to be filled by `resolve_operational_defaults()`.
  - Update in the same step: `tests/test_service_auth.py` (new precedence cases, rewrite of the host-overrides-repo expectation, double-apply regression test, env layer, `None` default) and `tests/test_orchestration_profiles.py`.
- **Verification**: `python .along/scripts/test.py tests/test_service_auth.py tests/test_orchestration_profiles.py -q`.

### Step 2: Wire orchestrators, daemon, runs API, UI & smoke pipeline
- **Owner**: Orchestrator & Service Integration (`scripts/alongkit/orchestrator.py`, `scripts/alongkit/daemon.py`, `scripts/alongkit/commands/daemon.py`, `dashboard/api/runs_api.py`, `scripts/alongkit/commands/ops.py`, `packages/dashboard-ui/src/components/RunLauncherModal.tsx`, `tests/webdev/dashboard-visual-smoke/pipeline.yaml`, `.along/service.example.yaml`).
- **Changes**:
  - `orchestrator.py`: remove hardcoded runtimes from `DEFAULT_ROLES`; `load_role_config()` fills missing role runtimes from `resolve_operational_defaults(role=...)`; remove `"claude-code"` fallbacks at lines ~274, ~578, ~1483 and the label at ~1666 (show `unset` instead).
  - Preflight (fail fast, before any side effect such as worktree creation or claim):
    - `CrossRuntimeOrchestrator` when `dry_run=False` and `runner_factory is None`, for every role that will run.
    - `PipelineOrchestrator` before the first `kind == "agent"` stage under the same conditions; `run:`-only pipelines skip it.
    - `RunnerDaemon` run validation / enqueue and `POST /api/runs`: reject with HTTP 422 and the hint when the effective runtime is unset or missing; shell-only pipelines are accepted.
    - `along run <adapter>`: the adapter is a required positional, so preflight only checks the binary (respecting `--binary`); no new adapter-less form is added.
  - `along serve` / `along daemon` startup: print a `[Warning]` to stderr when no default runtime is resolved or its binary is missing; read-only Dashboard / KB / git routes keep working.
  - `RunLauncherModal.tsx`: the "Default" option shows the resolved runtime from the existing status payload (`Default (claude-code)` / `Default (unset)`); submitting with `unset` shows the API error. No new `any` / `as` (per `packages/dashboard-ui` rules).
  - `pipeline.yaml`: `runtime: ${env:ALONG_PIPELINE_RUNTIME:-}`; `compile.ps1 -Runtime` keeps passing `--runtime`.
  - `.along/service.example.yaml`: `runtime: "${env:ALONG_PIPELINE_RUNTIME:-}"` with a comment pointing to `along config set`.
  - Update in the same step: `tests/test_orchestrator.py`, `tests/test_pipeline_orchestrator.py`, `tests/test_daemon.py`, `tests/test_daemon_subprocess_pool.py`, `tests/test_dashboard_runs_api.py`, `packages/dashboard-ui/src/components/ServiceRuns.test.tsx` if it asserts the default label. Tests set runtime explicitly; `shutil.which` is patched so results never depend on the host `PATH`.
- **Verification**: `python .along/scripts/test.py tests/test_orchestrator.py tests/test_pipeline_orchestrator.py tests/test_daemon.py tests/test_daemon_subprocess_pool.py tests/test_dashboard_runs_api.py -q`; `/along-test` for `packages/dashboard-ui`; `tests/webdev/dashboard-visual-smoke/compile.ps1 -DryRun -Runtime claude-code`.

### Step 3: `along config` CLI & `along doctor`
- **Owner**: CLI & Diagnostics (`scripts/alongkit/commands/config.py`, `scripts/alongkit/commands/__init__.py`, `scripts/along_exec.py`, `scripts/alongkit/commands/doctor.py`).
- **Changes**:
  - `along config show [--role R] [--json]`: effective values with provenance from `resolve_operational_defaults()`, plus every contributing file; warns when several repo files set the same key.
  - `along config set [--scope repo|host] [--role R] [--runtime X] [--model M] [--effort E]` and `along config unset [--scope repo|host] [--role R] --runtime|--model|--effort`. Default scope: `repo`.
    - Allowed keys: `runtime`, `model`, `effort` (and `roles.<role>.*`). Anything else, any `REPO_FORBIDDEN_SECURITY_KEYS` member and `profile` are refused with exit code 2.
    - `--runtime` is validated against `ORCHESTRATOR_RUNTIMES`; `--effort` against the runner effort vocabulary; a missing binary is a warning, not an error (config can be prepared before install).
    - `--scope repo` writes `.along/config.yaml` (created if absent) via `ruamel.yaml` round-trip, preserving comments and unknown keys; if a higher-ranked repo file (`.along/config.yml`) also sets the key, the command warns that the write is shadowed.
    - `--scope host` writes `~/.along/config.json` (respecting `ALONG_HOME`) with `textio.write_text(atomic=True)`; never touches `~/.along/service.yaml`. The CLI performs the write itself, so an agent calls `along config set --scope host` instead of editing files outside the workspace (`[gate: workspace-containment]` unchanged).
    - Direct-execution guard; stdout carries data (`--json`), stderr carries messages.
  - Register `"config"` in `along_exec.py` `native_routers` and help, and in `commands/__init__.py`.
  - `_doctor_runtime_checks`: new "Execution runtime" block: resolved runtime/model/effort with provenance, binary check, `[WARN]` with the exact `along config set` hint when unset (warning, not error, so read-only repos stay green).
  - Add `tests/test_config_cli.py` (show/set/unset, both scopes under a temp `ALONG_HOME`, comment preservation, security-key and `profile` refusal, shadowing warning, `--json` shape); update `tests/test_subcommand_help.py`, `tests/test_cli_argparse.py`.
- **Verification**: `python .along/scripts/test.py tests/test_config_cli.py tests/test_subcommand_help.py tests/test_cli_argparse.py tests/test_alongkit.py -q`.

### Step 4: Skills, docs, changelog & full gate
- **Owner**: Documentation & QA (`skills/along-init/SKILL.md`, `AGENTS.md` `## Project specifics` only, `docs/topic--cli-reference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--vps-service-and-access.md`, `CHANGELOG.md`).
- **Changes**:
  - `skills/along-init/SKILL.md`: during setup (or on user request) ask for the runtime and run `along config set`; never pick one silently.
  - `AGENTS.md`: one line under `## Project specifics` (outside the managed `along-init` block, which would be overwritten).
  - Docs: `along config` reference, precedence table, env var names, preflight behavior, migration note for existing VPS installs (`along config set --scope host --runtime claude-code` restores the old behavior).
  - `CHANGELOG.md`: "Breaking" entry for both behavior changes, with the migration command.
- **Verification**: see Verification Plan.

## Verification Plan
- Targeted suites per step (above), then the full suite: `python .along/scripts/test.py -q`.
- `python scripts/along_kb_sync.py --check`; `python scripts/along_exec.py sanitize`; `along lint`.
- Manual negative check with a clean temp `ALONG_HOME` and no repo config:
  - `along config show --json` -> `runtime: null`, provenance `unset`.
  - `along orchestrate ...` (non-dry-run) -> exit code 1 with the `along config set` hint, no worktree created.
  - `along doctor` -> `[WARN]` with the same hint.
  - `along config set --runtime claude-code` -> `show` reports provenance `repo:.along/config.yaml`.
  - `along config set --scope repo cookie_secret` style input -> refused, exit code 2.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 remove silent fallbacks | 1, 2 |
| REQ-2 precedence + host-only security / autonomous | 0, 1, 3 |
| REQ-3 fail-fast preflight | 1, 2 |
| REQ-4 `along config` CLI | 3 |
| REQ-5 doctor, skills, docs, tests | 1-4 |

## Risks & Rollback
- **Existing installs stop running LLM jobs after upgrade.** Mitigation: startup warning, `along doctor` hint, CHANGELOG migration command, one-command fix.
- **Precedence inversion changes the effective runtime on hosts that set it in `service.yaml` top-level while the repo sets another.** Mitigation: the ADR and docs call this out; `along config show` exposes provenance; `repos.<key>` still lets the operator pin per repo.
- **Tests that relied on the implicit default.** Mitigation: tests updated in the same step as the code they cover; `shutil.which` patched for hermeticity.
- **Rollback:** revert the feature commits; no data migration is involved (config files written by `along config` remain valid input for the old loader).
