---
protocol: along
slug: explicit-runtime-config-and-precedence
type: decision
title: "Explicit runtime configuration and operational precedence"
date: 2026-12-14
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-14--explicit-runtime-config-and-precedence - Explicit runtime configuration and operational precedence

- Date: 2026-12-14
- Status: accepted
- Context: Along silently hardcoded claude-code (in service_config.DEFAULT_RUNTIME, implicit profiles, and orchestrator) and opencode (in dashboard-visual-smoke/pipeline.yaml), applied ~/.along/config.json twice in load_service_config, let host top-level service.yaml override repo .along/config.* operational defaults, and lacked an along config CLI to inspect or configure defaults safely.
- Decision: 1) Remove silent runtime fallbacks (DEFAULT_RUNTIME = None; implicit direct/team-native profiles, DEFAULT_ROLES, and pipeline stages leave runtime unset unless configured; explicit multi-runtime profiles like cross-tiered retain per-role runtimes). Fail fast in preflight before side effects when real LLM execution lacks a runtime or binary, with an actionable along config set hint, while read-only routes and shell-only pipelines succeed without a runtime. 2) Unify operational resolution (runtime, model, effort, and daemon operational keys) in service_config.resolve_operational_defaults() with provenance and low-to-high precedence: ~/.along/config.json (applied once) < ~/.along/service.yaml top-level / --config / ALONG_SERVICE_CONFIG < repo along.* / .along/config.* < host service.yaml repos.<repo_key> (kept above repo so VPS operators can pin per-repo settings without env) < env ALONG_PIPELINE_RUNTIME / ALONG_PIPELINE_MODEL / ALONG_PIPELINE_EFFORT (ALONG_RUNTIME stays host-harness identity) < explicit CLI/UI/API overrides. 3) Keep REPO_FORBIDDEN_SECURITY_KEYS host-only, autonomous profile env-only, and model optional. 4) Provide along config show|set|unset writing only runtime/model/effort to .along/config.yaml or ~/.along/config.json and refusing security keys and profile.
- Consequences: Breaking behavior changes: unconfigured hosts fail fast instead of running claude-code implicitly, and repo .along/config.* now overrides host top-level operational defaults (while repos.<repo_key> still pins per-repo host overrides). Existing installs migrate with: along config set --scope host --runtime claude-code.
