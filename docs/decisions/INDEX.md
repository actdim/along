---
protocol: along
slug: decisions-index
title: Architectural Decision Records
type: index
tags: [adr, architecture, decisions, index]
---

<!-- Generated projection from .along/DECISIONS. Do not edit by hand. Run: along decision sync -->

# Architectural Decision Records (ADRs)

This directory contains the project's Architectural Decision Records.
Decisions are authored and maintained in `.along/DECISIONS/` and published here as first-class documentation.

## Active Decisions (66)

- **[along-v200-rebranding-and-namespace-isolation](./ADR-2026-08-27--along-v200-rebranding-and-namespace-isolation.md)** - Along v2.0.0: Rebranding, Isolated .along/ Directory, along-* Skill Prefixes, and protocol: along Metadata
- **[autonomous-multi-mode-dashboard-and-analytics-engine](./ADR-2026-08-27--autonomous-multi-mode-dashboard-and-analytics-engine.md)** - Autonomous Multi-Mode Repository Dashboard & Analytics Engine
- **[mandatory-code-review-and-blast-radius-impact-gate](./ADR-2026-08-27--mandatory-code-review-and-blast-radius-impact-gate.md)** - Mandatory Agentic Code Review & Blast Radius Impact Assessment Gate
- **[unified-along-wrap-commit-and-lifecycle-runners](./ADR-2026-08-27--unified-along-wrap-commit-and-lifecycle-runners.md)** - Unified /along-wrap, Smart /along-commit, and Lifecycle Execution Suite (/along-build, /along-test, /along-dev)
- **[frontend-dynstruct-architecture-and-msgmesh-adapters](./ADR-2026-08-28--frontend-dynstruct-architecture-and-msgmesh-adapters.md)** - Frontend Architecture: Dynstruct Component Architecture, MessageMesh Integration, and NSwag Adapters
- **[llm-wiki-docs-architecture-and-singular-skills-refactoring](./ADR-2026-08-30--llm-wiki-docs-architecture-and-singular-skills-refactoring.md)** - LLM-Wiki Knowledge Base Architecture in docs/, .archive/ Isolation & Singular Domain-First Skills Refactoring
- **[multi-agent-protocol-along-team-and-goal-integration](./ADR-2026-08-30--multi-agent-protocol-along-team-and-goal-integration.md)** - Multi-Agent Development Protocol (along-team), Sequential State Machine, Living Plan, and /goal Integration
- **[concurrency-projections-and-context-deprecation](./ADR-2026-08-31--concurrency-projections-and-context-deprecation.md)** - Multi-Branch Concurrency, Derived Projections, Context Deprecation, and Mandatory Issue Anchoring
- **[global-self-diagnostics-and-feedback-subsystem](./ADR-2026-08-31--global-self-diagnostics-and-feedback-subsystem.md)** - Global Self-Diagnostics, PII Redaction, and Multi-Transport Feedback Engine
- **[session-scoped-blackboard-memory-and-role-contracts](./ADR-2026-08-31--session-scoped-blackboard-memory-and-role-contracts.md)** - Session-Scoped Blackboard Memory, Strict Multi-Agent Role Contracts, and Mandatory Architectural Rationale Standards
- **[frontmatter-on-ruamel-yaml](./ADR-2026-09-01--frontmatter-on-ruamel-yaml.md)** - Front-matter on ruamel.yaml, with uv for Dependency Delivery
- **[installers-never-delete-what-they-did-not-write](./ADR-2026-09-01--installers-never-delete-what-they-did-not-write.md)** - The Installers Copy, an Engine Decides, and a Manifest Remembers
- **[migration-never-deletes-a-destination](./ADR-2026-09-01--migration-never-deletes-a-destination.md)** - A Migration Merges, Backs Up, and Defaults to a Dry Run
- **[release-gates-before-mutations](./ADR-2026-09-01--release-gates-before-mutations.md)** - Gates Precede Mutations, and a Release Is Transactional
- **[requirement-traceability-and-public-surface-gate](./ADR-2026-09-01--requirement-traceability-and-public-surface-gate.md)** - Requirement Traceability Matrix, Public Surface Discovery & Reviewer Coverage Gate
- **[shared-engine-package](./ADR-2026-09-01--shared-engine-package.md)** - Shared Implementation Package for the Engines (scripts/alongkit/)
- **[typography-rule-scope](./ADR-2026-09-01--typography-rule-scope.md)** - Scope and Enforcement Mode of the ASCII Typography Rule
- **[engineering-provenance-and-dual-track-artifact-loop](./ADR-2026-09-06--engineering-provenance-and-dual-track-artifact-loop.md)** - Engineering Provenance, Dual-Track UI Projections, and Loop Trace Disambiguation
- **[provider-agnostic-subagent-abstraction](./ADR-2026-09-06--provider-agnostic-subagent-abstraction.md)** - Provider-Agnostic Subagent Primitives and Single-Agent Degradation in along-team
- **[authored-vs-compiled-documentation-boundaries](./ADR-2026-09-07--authored-vs-compiled-documentation-boundaries.md)** - Authored vs Compiled Documentation Boundaries and Automated Consistency Gates
- **[ban-file-uri-scheme-in-markdown-links](./ADR-2026-09-07--ban-file-uri-scheme-in-markdown-links.md)** - Ban file:// Scheme in Markdown Links in Favor of Standard Relative Links
- **[bounded-context-budget-and-active-projections](./ADR-2026-09-07--bounded-context-budget-and-active-projections.md)** - Bounded Context Budget, Active Constraints Projection, and Sliding Window Issues
- **[durable-session-blackboard-and-canonical-cli](./ADR-2026-09-07--durable-session-blackboard-and-canonical-cli.md)** - Durable Multi-Agent Session Blackboard and Canonical CLI Skill Execution
- **[revert-git-stat-cache-workarounds](./ADR-2026-09-07--revert-git-stat-cache-workarounds.md)** - Revert GIT_OPTIONAL_LOCKS and diff.autoRefreshIndex to Preserve Git Stat-Cache Integrity
- **[subproject-git-path-resolution-under-intent-gate](./ADR-2026-09-07--subproject-git-path-resolution-under-intent-gate.md)** - Relative Path Prefixing for Subproject Git Revisions under Intent Gate
- **[error-handling-and-failure-visibility](./ADR-2026-09-09--error-handling-and-failure-visibility.md)** - Explicit Error Handling, Failure Visibility, and Centralized Diagnostics
- **[kb-search-in-memory-ranking-vs-sqlite-fts5](./ADR-2026-09-09--kb-search-in-memory-ranking-vs-sqlite-fts5.md)** - In-Memory Word-Boundary Token Indexing and Ranking over SQLite FTS5
- **[untracked-dashboard-artifacts-and-projection-policy](./ADR-2026-09-09--untracked-dashboard-artifacts-and-projection-policy.md)** - Untracked Dashboard Artifacts and Derived Projection Boundary
- **[version-ssot-consolidation-and-dynamic-packaging](./ADR-2026-09-09--version-ssot-consolidation-and-dynamic-packaging.md)** - Single Source of Truth Versioning, PEP 621 Dynamic Hatchling Packaging, and Skill Manifest Decoupling
- **[declarative-gate-engine-and-traceability](./ADR-2026-09-13--declarative-gate-engine-and-traceability.md)** - Declarative Gate Engine and Protocol Traceability Matrix
- **[runtime-worktree-isolation-and-readiness](./ADR-2026-09-13--runtime-worktree-isolation-and-readiness.md)** - Runtime-Native Git Worktree Workspace Isolation and Environment Readiness
- **[oneliner-installer-bootstrap-over-binary-dist](./ADR-2026-09-21--oneliner-installer-bootstrap-over-binary-dist.md)** - One-Liner Self-Bootstrapping Installer and Update Harmonization Over Binary Distribution
- **[telegram-remote-operational-gateway-and-semi-autonomous-mode](./ADR-2026-09-23--telegram-remote-operational-gateway-and-semi-autonomous-mode.md)** - Telegram Remote Operational Gateway & Semi-Autonomous Mode vs Interactive IDE
- **[decouple-code-review-graph-from-mcp-to-direct-cli](./ADR-2026-09-27--decouple-code-review-graph-from-mcp-to-direct-cli.md)** - Decouple code-review-graph from MCP to Direct CLI Execution
- **[opt-in-git-hooks-supersede-zero-git-hooks](./ADR-2026-09-29--opt-in-git-hooks-supersede-zero-git-hooks.md)** - Opt-in git hooks and CI supersede the Zero Git Hooks invariant
- **[projection-merge-driver-defers-recompile](./ADR-2026-09-29--projection-merge-driver-defers-recompile.md)** - Projection merge driver keeps ours and defers recompilation
- **[agent-session-bindings](./ADR-2026-10-01--agent-session-bindings.md)** - Agent-Session Issue Bindings and Plan Approval
- **[single-vision-hybrid-reconcile](./ADR-2026-10-04--single-vision-hybrid-reconcile.md)** - One VISION per context: mechanical reconcile, agent restructure; git-bounded REF blocks
- **[session-event-ledger-feeds-telemetry](./ADR-2026-10-05--session-event-ledger-feeds-telemetry.md)** - Session Event Ledger Is the Source of Truth; Telemetry Is a Projection
- **[subproject-boundary-is-git-or-explicit-init](./ADR-2026-10-06--subproject-boundary-is-git-or-explicit-init.md)** - Subproject boundary is a nested .git or an explicit along init
- **[along-installation-is-state-not-agents-md](./ADR-2026-10-07--along-installation-is-state-not-agents-md.md)** - An Along installation is Along state, never an AGENTS.md
- **[gate-friction-fixes](./ADR-2026-10-11--gate-friction-fixes.md)** - Gate friction fixes of 2026-10-11
- **[docker-isolation-now-gvisor-later](./ADR-2026-10-17--docker-isolation-now-gvisor-later.md)** - Autonomous mode isolation: one Docker container per environment now, gVisor runtime later
- **[entity-model-slimmed](./ADR-2026-10-19--entity-model-slimmed.md)** - Entity model slimmed: spike is an issue type, risks and checklists retired
- **[gate-denials-are-ledger-events](./ADR-2026-10-23--gate-denials-are-ledger-events.md)** - Gate Denials Are Ledger Events; Closing Requires Resolution or User-Verified Disclosure
- **[issue-plans-approved-ahead](./ADR-2026-10-23--issue-plans-approved-ahead.md)** - Issue plans live with the ticket; only the CLI approves them
- **[along-core-and-dash-extra](./ADR-2026-10-29--along-core-and-dash-extra.md)** - Along Core and Dash Extra Architecture
- **[children-allowed-for-cross-context-links-only](./ADR-2026-11-10--children-allowed-for-cross-context-links-only.md)** - Children allowed for cross-context links only
- **[feedback-inbox-and-pr-transport](./ADR-2026-11-13--feedback-inbox-and-pr-transport.md)** - Feedback Inbox Location and GitHub PR Transport
- **[issue-test-scoping-policy](./ADR-2026-11-13--issue-test-scoping-policy.md)** - Issue-Level Test Scoping and Verify Policy Invariants
- **[named-orchestration-profiles-and-openobserve-telemetry](./ADR-2026-11-14--named-orchestration-profiles-and-openobserve-telemetry.md)** - Named Orchestration Profiles and OpenObserve OTLP Telemetry
- **[stop-gate-session-attribution-and-trace-denials](./ADR-2026-11-14--stop-gate-session-attribution-and-trace-denials.md)** - Stop Gate Session Attribution and Trace-Backed Denials
- **[drivers-bound-per-clone-merge-protection-committed](./ADR-2026-11-15--drivers-bound-per-clone-merge-protection-committed.md)** - Merge drivers are bound per clone; committed .gitattributes carries only built-in -merge protection
- **[acp-first-runtime-bridge](./ADR-2026-12-09--acp-first-runtime-bridge.md)** - ACP-shaped run events and ACP client as the default runtime transport
- **[orchestrator-owned-write-delegation](./ADR-2026-12-09--orchestrator-owned-write-delegation.md)** - Write-capable delegation goes through the orchestrator; native subagents stay read-only
- **[run-telemetry-dual-source](./ADR-2026-12-09--run-telemetry-dual-source.md)** - Run telemetry combines the hook ledger and the runtime event stream
- **[explicit-runtime-config-and-precedence](./ADR-2026-12-14--explicit-runtime-config-and-precedence.md)** - Explicit runtime configuration and operational precedence
- **[unified-host-config-yaml](./ADR-2026-12-14--unified-host-config-yaml.md)** - Host settings live in one YAML file; secrets only in .env by reference
- **[typed-history-entries](./ADR-2026-12-19--typed-history-entries.md)** - Typed HISTORY entries and a managed CHANGELOG journal block
- **[unified-repo-config-yaml](./ADR-2026-12-19--unified-repo-config-yaml.md)** - Repository settings live in .along/config.yaml; host and repo share one YAML/migration engine
- **[denial-ack-and-approve-settlement](./ADR-2026-12-23--denial-ack-and-approve-settlement.md)** - Denial settlement: ack counts a reply after the denial, approve needs one
- **[gates-never-read-command-text](./ADR-2026-12-23--gates-never-read-command-text.md)** - Gates never read shell command text
- **[session-start-token-target-4500](./ADR-2026-12-23--session-start-token-target-4500.md)** - Session-start reads are budgeted at 4,500 tokens; CONSTRAINTS.md lists ADR keys only
- **[closed-issues-archived-by-completion-month](./ADR-2026-12-24--closed-issues-archived-by-completion-month.md)** - Closed issues are archived by completion month; no numeric ids
- **[done-is-a-wrap-delivery-with-shared-decisions](./ADR-2026-12-24--done-is-a-wrap-delivery-with-shared-decisions.md)** - Done is a delivery closed only by wrap; lifecycle decisions live in one module
- **[one-installed-engine-and-hard-stop](./ADR-2026-12-25--one-installed-engine-and-hard-stop.md)** - One installed engine; a repository the engine does not fit stops the work

## Superseded & Retired Decisions (9)

- **[single-file-append-only-decisions](./ADR-2026-08-15--single-file-append-only-decisions.md)** - Single-file append-only DECISIONS.md over multi-file MADR/Nygard *(superseded by bounded-context-budget-and-active-projections)*
- **[code-graph-mcp-and-hybrid-kb-search](./ADR-2026-08-26--code-graph-mcp-and-hybrid-kb-search.md)** - Code Graph & Hybrid Knowledge Base Search MCP Integration *(superseded by decouple-code-review-graph-from-mcp-to-direct-cli)*
- **[protocol-v120-knowledge-base-architecture](./ADR-2026-08-26--protocol-v120-knowledge-base-architecture.md)** - Protocol v1.2.0 & Knowledge Base (KB) Architecture Standard *(superseded by llm-wiki-docs-architecture-and-singular-skills-refactoring)*
- **[entity-relationships-unidirectional-graph-and-canonical-slugs](./ADR-2026-08-27--entity-relationships-unidirectional-graph-and-canonical-slugs.md)** - Entity Relationships, Unidirectional Graph Storage & Canonical Slug Invariance *(superseded by children-allowed-for-cross-context-links-only)*
- **[protocol-v150-automated-entities-and-intent-heuristics](./ADR-2026-08-27--protocol-v150-automated-entities-and-intent-heuristics.md)** - Protocol v1.5.0: Automated Entity Ecosystem & Zero-Friction Intent Recognition *(superseded by entity-relationships-unidirectional-graph-and-canonical-slugs)*
- **[universal-version-bumping-and-scripts-ecosystem](./ADR-2026-08-27--universal-version-bumping-and-scripts-ecosystem.md)** - Universal Project Version Bumping & Repository Scripts Ecosystem (.along/scripts/) *(superseded by version-ssot-consolidation-and-dynamic-packaging)*
- **[windows-git-concurrency-and-index-lock-mitigation](./ADR-2026-09-06--windows-git-concurrency-and-index-lock-mitigation.md)** - Windows Git Concurrency Hardening: Disabling Optional Locks and Preload Races *(superseded by revert-git-stat-cache-workarounds)*
- **[gates-judge-results-not-commands](./ADR-2026-10-17--gates-judge-results-not-commands.md)** - Gates judge results, not commands *(superseded by gates-never-read-command-text)*
- **[along-core-and-modular-extras](./ADR-2026-10-23--along-core-and-modular-extras.md)** - Along Core and Modular Extras Architecture *(superseded by along-core-and-dash-extra)*
