---
protocol: along
slug: unified-host-config-yaml
type: decision
title: "Host settings live in one YAML file; secrets only in .env by reference"
date: 2026-12-14
status: accepted
tags: [adr, architecture, decision]
supersedes: [explicit-runtime-config-and-precedence]
---

# ADR-2026-12-14--unified-host-config-yaml - Host settings live in one YAML file; secrets only in .env by reference

- Date: 2026-12-14
- Status: accepted
- Supersedes: `ADR-2026-12-14--explicit-runtime-config-and-precedence` (ranks 1-2)
- Context: Non-secret host settings were split across ~/.along/config.json (telemetry, feedback transports, context_roots, defaults) and unreleased ~/.along/service.yaml (daemon bind, Telegram, operators, repos), while upcoming inference configuration needed a single home without creating a third config file.
- Decision: Consolidate all non-secret host settings into ~/.along/config.yaml validated against config/along-host-config.schema.json via alongkit.hostconfig, move secrets strictly to ~/.along/.env via `${env:NAME}` interpolation (refusing literal secrets and validating `*_env` variable names), remove ~/.along/service.yaml discovery, isolate daemon service.telegram from feedback transports, and supersede ranks 1-2 of explicit-runtime-config-and-precedence with host-config (~/.along/config.yaml) < host-override (ALONG_SERVICE_CONFIG / --config).
- Consequences: Breaking change: existing ~/.along/config.json is lazily migrated (with byte-exact backup under ~/.along/.migration-backup/ and secret extraction into ~/.along/.env) or explicitly via along config migrate; along-feedback config init never overwrites existing files; daemon no longer reads feedback chat_id; along config --scope host edits defaults: round-trip via ruamel.yaml. Complements ADR-2026-12-14--explicit-runtime-config-and-precedence (keeping DEFAULT_RUNTIME = None, repo-over-host precedence, and host-only security boundaries active) while superseding ranks 1-2.
