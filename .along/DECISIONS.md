<!-- Generated projection from .along/DECISIONS/*.md. Do not edit by hand. Run: along decision sync -->
# Decisions (ADR Projection Board)

## Active Decisions (66, newest 30 shown)

- [One installed engine; a repository the engine does not fit stops the work](DECISIONS/ADR-2026-12-25--one-installed-engine-and-hard-stop.md)
- [Done is a delivery closed only by wrap; lifecycle decisions live in one module](DECISIONS/ADR-2026-12-24--done-is-a-wrap-delivery-with-shared-decisions.md)
- [Closed issues are archived by completion month; no numeric ids](DECISIONS/ADR-2026-12-24--closed-issues-archived-by-completion-month.md)
- [Session-start reads are budgeted at 4,500 tokens; CONSTRAINTS.md lists ADR keys only](DECISIONS/ADR-2026-12-23--session-start-token-target-4500.md)
- [Gates never read shell command text](DECISIONS/ADR-2026-12-23--gates-never-read-command-text.md)
- [Denial settlement: ack counts a reply after the denial, approve needs one](DECISIONS/ADR-2026-12-23--denial-ack-and-approve-settlement.md)
- [Repository settings live in .along/config.yaml; host and repo share one YAML/migration engine](DECISIONS/ADR-2026-12-19--unified-repo-config-yaml.md)
- [Typed HISTORY entries and a managed CHANGELOG journal block](DECISIONS/ADR-2026-12-19--typed-history-entries.md)
- [Host settings live in one YAML file; secrets only in .env by reference](DECISIONS/ADR-2026-12-14--unified-host-config-yaml.md)
- [Explicit runtime configuration and operational precedence](DECISIONS/ADR-2026-12-14--explicit-runtime-config-and-precedence.md)
- [Run telemetry combines the hook ledger and the runtime event stream](DECISIONS/ADR-2026-12-09--run-telemetry-dual-source.md)
- [Write-capable delegation goes through the orchestrator; native subagents stay read-only](DECISIONS/ADR-2026-12-09--orchestrator-owned-write-delegation.md)
- [ACP-shaped run events and ACP client as the default runtime transport](DECISIONS/ADR-2026-12-09--acp-first-runtime-bridge.md)
- [Merge drivers are bound per clone; committed .gitattributes carries only built-in -merge protection](DECISIONS/ADR-2026-11-15--drivers-bound-per-clone-merge-protection-committed.md)
- [Stop Gate Session Attribution and Trace-Backed Denials](DECISIONS/ADR-2026-11-14--stop-gate-session-attribution-and-trace-denials.md)
- [Named Orchestration Profiles and OpenObserve OTLP Telemetry](DECISIONS/ADR-2026-11-14--named-orchestration-profiles-and-openobserve-telemetry.md)
- [Issue-Level Test Scoping and Verify Policy Invariants](DECISIONS/ADR-2026-11-13--issue-test-scoping-policy.md)
- [Feedback Inbox Location and GitHub PR Transport](DECISIONS/ADR-2026-11-13--feedback-inbox-and-pr-transport.md)
- [Children allowed for cross-context links only](DECISIONS/ADR-2026-11-10--children-allowed-for-cross-context-links-only.md)
- [Along Core and Dash Extra Architecture](DECISIONS/ADR-2026-10-29--along-core-and-dash-extra.md)
- [Issue plans live with the ticket; only the CLI approves them](DECISIONS/ADR-2026-10-23--issue-plans-approved-ahead.md)
- [Gate Denials Are Ledger Events; Closing Requires Resolution or User-Verified Disclosure](DECISIONS/ADR-2026-10-23--gate-denials-are-ledger-events.md)
- [Entity model slimmed: spike is an issue type, risks and checklists retired](DECISIONS/ADR-2026-10-19--entity-model-slimmed.md)
- [Autonomous mode isolation: one Docker container per environment now, gVisor runtime later](DECISIONS/ADR-2026-10-17--docker-isolation-now-gvisor-later.md)
- [Gate friction fixes of 2026-10-11](DECISIONS/ADR-2026-10-11--gate-friction-fixes.md)
- [An Along installation is Along state, never an AGENTS.md](DECISIONS/ADR-2026-10-07--along-installation-is-state-not-agents-md.md)
- [Subproject boundary is a nested .git or an explicit along init](DECISIONS/ADR-2026-10-06--subproject-boundary-is-git-or-explicit-init.md)
- [Session Event Ledger Is the Source of Truth; Telemetry Is a Projection](DECISIONS/ADR-2026-10-05--session-event-ledger-feeds-telemetry.md)
- [One VISION per context: mechanical reconcile, agent restructure; git-bounded REF blocks](DECISIONS/ADR-2026-10-04--single-vision-hybrid-reconcile.md)
- [Agent-Session Issue Bindings and Plan Approval](DECISIONS/ADR-2026-10-01--agent-session-bindings.md)

Older decisions (36): docs/decisions/INDEX.md

## Superseded & Retired Decisions (9)

- single-file-append-only-decisions -> bounded-context-budget-and-active-projections
- code-graph-mcp-and-hybrid-kb-search -> decouple-code-review-graph-from-mcp-to-direct-cli
- protocol-v120-knowledge-base-architecture -> llm-wiki-docs-architecture-and-singular-skills-refactoring
- entity-relationships-unidirectional-graph-and-canonical-slugs -> children-allowed-for-cross-context-links-only
- protocol-v150-automated-entities-and-intent-heuristics -> entity-relationships-unidirectional-graph-and-canonical-slugs
- universal-version-bumping-and-scripts-ecosystem -> version-ssot-consolidation-and-dynamic-packaging
- windows-git-concurrency-and-index-lock-mitigation -> revert-git-stat-cache-workarounds
- gates-judge-results-not-commands -> gates-never-read-command-text
- along-core-and-modular-extras -> along-core-and-dash-extra
