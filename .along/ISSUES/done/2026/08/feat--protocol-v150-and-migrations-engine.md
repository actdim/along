---
protocol: along
slug: feat--protocol-v150-and-migrations-engine
type: feat
status: done
priority: critical
created: 2026-08-27
updated: 2026-08-27
completed: 2026-08-27
agent: antigravity
tags: [protocol, migration, rules, sync-history]
milestone: v1.5.0-dashboard-and-analytics
blocked_by: []
related: []
---

# Protocol v1.5.0 and Versioned Migration Engine

Implemented in commits `aa44ba7` and `044cb40` by `pavel.borodaev` and `antigravity`.

## Changes Made
- Upgraded protocol to v1.5.0 with full entity metadata ecosystem (`MILESTONES`, `RISKS`, `SPIKES`, `CHECKLISTS`, `SESSIONS`).
- Implemented versioned migration engine `skills/along-init/migrate_protocol.py` with automatic entity synthesis and typography sanitization.
- Created Language Rule Packs in `rules/` (C#, TypeScript, JavaScript, Python, Rust).
- Built `/along-sync-history` skill and `analyze_git_history.py` for automated Git reconciliation.
- Added ADR #004 in `.along/DECISIONS.md` and migration guide in `docs/MIGRATIONS.md`.

## Acceptance Criteria
- [x] Legacy record, closed before the acceptance-criteria convention. Delivered in aa44ba70 (feat(release): v1.5.1 - Protocol upgrade, migration engine, Language Rule Packs), 044cb407 (fix(skills): populate sync-history SKILL.md and analyze_git_history.py).
