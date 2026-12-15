---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-15
slug: multi-root-workspace-and-containment
agent: antigravity
branch: main
commit: 3ce8945c
summary: Implemented multi-root workspace hook routing across all adapters and preflight, host containment.read_roots and exact-path per-repo repos.<path>.containment.write_roots with anti-self-escalation and GLOBAL_READ_DIRS write protection, runtime-scoped user-level Claude/Codex writable roots, and canonical read_roots with allowed_roots alias.
issues_advanced: []
issues_completed: [feat--multi-root-workspace-and-containment]
decisions: []
files: [.along/ISSUES/feat--multi-root-workspace-and-containment.md, CHANGELOG.md, config/along-host-config.example.yaml, config/along-host-config.schema.json, docs/topic--cli-reference.md, docs/topic--declarative-gates-and-traceability.md, scripts/along_hook.py, scripts/alongkit/commands/issue.py, scripts/alongkit/commands/lifecycle.py, scripts/alongkit/hookpreflight.py, scripts/alongkit/hooks/adapters/antigravity.py, scripts/alongkit/hooks/adapters/claude.py, scripts/alongkit/hooks/adapters/codex.py, scripts/alongkit/hooks/adapters/dsh.py, scripts/alongkit/hooks/adapters/generic.py, scripts/alongkit/hooks/adapters/normalize.py, scripts/alongkit/hooks/adapters/pi.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/hooks/default_gates.yaml, scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/models.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/hostconfig.py, scripts/alongkit/repo.py, scripts/alongkit/session.py, tests/test_hook_activation.py, tests/test_hostconfig.py, tests/test_workspace_containment.py]
---

# Session: Multi root workspace and containment

## Summary
Implemented multi-root workspace hook routing across all adapters and preflight, host containment.read_roots and exact-path per-repo repos.<path>.containment.write_roots with anti-self-escalation and GLOBAL_READ_DIRS write protection, runtime-scoped user-level Claude/Codex writable roots, and canonical read_roots with allowed_roots alias.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: multi-root-workspace-and-containment
- 2026-12-15T12:38:19Z plan approved (along plan approve) approved_via: cli-unverified, plan_sha256: e7731d19f9b7
- 2026-12-15T12:40:04Z edit scripts/alongkit/hooks/models.py
- 2026-12-15T12:40:05Z edit scripts/alongkit/hooks/adapters/normalize.py
- 2026-12-15T12:40:06Z edit scripts/alongkit/repo.py
- 2026-12-15T12:40:43Z edit scripts/alongkit/hookpreflight.py (x2)
- 2026-12-15T12:40:44Z edit scripts/alongkit/hooks/adapters/antigravity.py
- 2026-12-15T12:40:45Z edit scripts/alongkit/hooks/adapters/claude.py
- 2026-12-15T12:40:46Z edit scripts/alongkit/hooks/adapters/codex.py
- 2026-12-15T12:40:47Z edit scripts/alongkit/hooks/adapters/dsh.py
- 2026-12-15T12:41:02Z edit scripts/alongkit/hooks/adapters/generic.py
- 2026-12-15T12:41:03Z edit scripts/alongkit/hooks/adapters/pi.py
- 2026-12-15T12:41:04Z edit scripts/along_hook.py
- 2026-12-15T12:41:18Z edit scripts/alongkit/hooks/engine.py (x2)
- 2026-12-15T12:42:08Z edit scripts/alongkit/hostconfig.py
- 2026-12-15T12:42:09Z edit config/along-host-config.example.yaml
- 2026-12-15T12:42:10Z edit config/along-host-config.schema.json
- 2026-12-15T12:42:11Z edit scripts/alongkit/commands/lifecycle.py
- 2026-12-15T12:42:12Z edit scripts/alongkit/commands/issue.py
- 2026-12-15T12:43:18Z edit scripts/alongkit/hostconfig.py
- 2026-12-15T12:43:19Z edit scripts/alongkit/hooks/containment.py
- 2026-12-15T12:43:20Z edit scripts/alongkit/hooks/default_gates.yaml
- 2026-12-15T12:43:21Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-15T12:43:22Z edit scripts/alongkit/session.py
- 2026-12-15T12:45:38Z edit tests/test_workspace_containment.py (x2)
- 2026-12-15T12:45:39Z edit tests/test_hook_activation.py
- 2026-12-15T12:45:40Z edit tests/test_hostconfig.py
- 2026-12-15T12:46:06Z edit docs/topic--declarative-gates-and-traceability.md
- 2026-12-15T12:46:07Z edit docs/topic--cli-reference.md
- 2026-12-15T12:46:08Z edit CHANGELOG.md
- 2026-12-15T12:51:01Z edit scripts/alongkit/repo.py
- 2026-12-15T12:51:29Z edit .along/ISSUES/feat--multi-root-workspace-and-containment.md
