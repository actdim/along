---
protocol: along
protocol_version: "4.9.1"
slug: explicit-runtime-config-and-cli
type: feat
status: done
completed: 2026-12-14
priority: high
created: 2026-12-09
updated: 2026-12-14
agent: antigravity
tags: [config, orchestrator, daemon, cli, docs]
blocked_by: []
related: []
plan_status: approved
---

# Explicit runtime configuration, repo-over-host precedence, and along config CLI

Currently, Along silently hardcodes `"claude-code"` (in `service_config.DEFAULT_RUNTIME`, `orchestration_profiles.BUILTIN_PROFILES` / `BUILTIN_PIPELINES`, and `orchestrator.py`) and `"opencode"` (in `tests/webdev/dashboard-visual-smoke/pipeline.yaml`) as implicit fallbacks. Meanwhile, direct CLI/orchestrator calls (`along orchestrate`, `compile.ps1`) ignore host-level configuration (`~/.along/service.yaml`, `~/.along/config.json`, `~/.along/.env`), and no `along config` CLI exists to let operators or harnesses inspect and configure runtime/model/effort defaults safely within `workspace-containment` and `REPO_FORBIDDEN_SECURITY_KEYS` boundaries.

This feature removes silent hardcoded LLM runtime fallbacks, enforces repo-over-host precedence for permitted operational settings while keeping security keys strictly host-only, adds fail-fast preflight validation before any LLM invocation, and provides the `along config` CLI + documentation/skill instructions so any agent harness can configure Along cleanly.

## Requirements
- REQ-1: Remove hardcoded `"claude-code"` runtime fallbacks from `alongkit.service_config` (`DEFAULT_RUNTIME = None`), `alongkit.orchestration_profiles` (`BUILTIN_PIPELINES`, the implicitly used `direct` / `team-native` entries of `BUILTIN_PROFILES`, `validate_profile_dict`, `_normalize_stage_dict`, stage merge), and `alongkit.orchestrator` (`DEFAULT_ROLES`, role/stage fallbacks, `_instantiate_stage_runner`), and remove hardcoded `runtime: opencode` from `tests/webdev/dashboard-visual-smoke/pipeline.yaml` (`${env:ALONG_PIPELINE_RUNTIME:-}`). Explicitly selected multi-runtime profiles (`cross-tiered`) keep their per-role runtimes.
- REQ-2: Unify operational runtime/model/effort resolution in one helper (`service_config.resolve_operational_defaults`, with per-field provenance) used by `service_config`, `orchestration_profiles`, `orchestrator`, `commands.ops`, `commands.config` and `commands.doctor`, with precedence (low -> high): `~/.along/config.json` (applied once; fixes the current double application) < `~/.along/service.yaml` top-level < repo `along.*` / `.along/config.*` < host `service.yaml` `repos.<repo_key>` < env `ALONG_PIPELINE_RUNTIME` / `ALONG_PIPELINE_MODEL` / `ALONG_PIPELINE_EFFORT` < explicit CLI/UI/API overrides. Per-role values (`roles.<role>.*`) follow the same ranking. `REPO_FORBIDDEN_SECURITY_KEYS` stay host-only, the `autonomous` profile stays env-only, and `model` stays optional (omitted `-m`/`--model` uses the harness's own default). The precedence change is recorded in an ADR.
- REQ-3: Add fail-fast preflight before any real LLM execution and before side effects (`CrossRuntimeOrchestrator` and `PipelineOrchestrator` agent stages when `dry_run=False` and `runner_factory is None`, `POST /api/runs` (HTTP 422), daemon run validation/enqueue, and `along run <adapter>` binary check honoring `--binary`), failing with an actionable `along config set` hint when `runtime` is unset or its runner binary is not found, while read-only Dashboard/KB/git commands and shell-only (`run:`) pipelines keep working without an LLM runtime.
- REQ-4: Implement `along config [show|set|unset]` (`scripts/alongkit/commands/config.py`, routed via `scripts/along_exec.py`) supporting `--scope repo|host` (default `repo`), `--runtime`, `--model`, `--effort`, `--role`, and `--json`; it writes only `runtime` / `model` / `effort` (top-level or `roles.<role>.*`), refuses security keys and `profile` with exit code 2, writes `.along/config.yaml` via comment-preserving `ruamel.yaml` (`--scope repo`) or `~/.along/config.json` atomically (`--scope host`), never touches `~/.along/service.yaml`, and warns when a write is shadowed by a higher-ranked file.
- REQ-5: Extend `along doctor` runtime checks (provenance, binary check, `[WARN]` with hint), update `skills/along-init/SKILL.md`, `AGENTS.md` `## Project specifics`, `docs/` (`topic--cli-reference.md`, `topic--multi-runtime-orchestration.md`, `topic--vps-service-and-access.md`), `.along/service.example.yaml`, `RunLauncherModal.tsx` (show the resolved default), and `CHANGELOG.md` (breaking-change entry with migration command), and add/update hermetic unit tests in the same step as the code they cover (`shutil.which` patched).

## Acceptance Criteria
- [x] Unconfigured repositories and hosts resolve `runtime: None` with provenance `unset` (zero silent `"claude-code"` fallback in `service_config`, `orchestration_profiles`, `orchestrator`, and `dashboard-visual-smoke/pipeline.yaml`).
- [x] Operational precedence is, low -> high: `~/.along/config.json` < `~/.along/service.yaml` top-level < repo `.along/config.*` < host `repos.<repo_key>` < env < CLI/UI overrides; `~/.along/config.json` is applied exactly once; `REPO_FORBIDDEN_SECURITY_KEYS` remain host-only.
- [x] Real LLM orchestration, daemon/API run creation, and `along run` fail fast (before worktree/claim side effects) with an actionable `along config set` error when `runtime` is missing or its binary is not found, while read-only Dashboard/CLI and `run:`-only pipelines succeed without a runtime.
- [x] `along config show|set|unset` configures repo and host operational defaults safely, reports provenance, and refuses security keys and `profile`; `along doctor` reports resolved runtime/model with provenance.
- [x] ADR recorded; CHANGELOG has a breaking-change entry with the migration command.
- [x] Skills/docs are updated, `along kb-sync --check`, `along sanitize` and `along lint` pass cleanly, and all unit tests pass via `python .along/scripts/test.py -q`.
