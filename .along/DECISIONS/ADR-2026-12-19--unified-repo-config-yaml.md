---
protocol: along
slug: unified-repo-config-yaml
type: decision
title: "Repository settings live in .along/config.yaml; host and repo share one YAML/migration engine"
date: 2026-12-19
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-19--unified-repo-config-yaml - Repository settings live in .along/config.yaml; host and repo share one YAML/migration engine

- Date: 2026-12-19
- Status: accepted
- Context: Repository settings were split across .along/config.json (read by hooks, verify, attribution, budget, decisions, repo, release, doctor, diagnostics, telegram) and .along/config.yaml|.yml/along.yaml/along.json (read by service_config, orchestration_profiles, telemetry/otlp, webdev, and written by along config set --scope repo). Additionally, root .env belonged to the project itself and risked leaking into Along.
- Decision: Consolidate all tracked repository settings into .along/config.yaml validated against config/along-repo-config.schema.json via alongkit.repoconfig. Extract shared YAML parsing, mtime/size caching, zero-import fast path, Compose secret guard (including telemetry.openobserve.auth and *.headers.Authorization), .env secret extraction, atomic comment-preserving editing, git-ignore safety checks, and transactional multi-source migration into alongkit.yamlcfg shared by both hostconfig.py and repoconfig.py. Never migrate repo files silently in loads, hooks, or gates; run explicit tracked migration via along config migrate --scope repo|all, along doctor --fix, or migrate_protocol.py (no in-repo backup; git history is the backup). Enforce one config.yaml + .env pair per level: drop reading root <repo>/.env in envcfg.load_dotenv_vars (precedence: process env > extra_dirs .env > .along/.env > ~/.along/.env); host-only security keys, write_roots, and profile: autonomous remain strictly refused in repo config.
- Consequences: Single source of truth for repo settings across all 16 readers/writers; unmigrated legacy files remain read in memory with a deprecation warning until migrated; literal secrets in legacy repo files move to git-ignored .along/.env (refusing to write if not ignorable); along doctor fails on tracked/unignored .along/.env, security violations, or schema errors, and warns on root .env-only variables referenced by .along/config.yaml; along init seeds .along/config.yaml at non-nested roots when no legacy file exists.
